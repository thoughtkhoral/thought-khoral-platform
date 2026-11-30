#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Exercise the production nginx image against an isolated synthetic upstream.

Removing/misrouting the public conversation prefix must fail these HTTP tests.
No real credentials, runtime state, database or provider are used.
"""
import argparse
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import tempfile
import time
import unittest
import uuid

UPSTREAM_IMAGE = 'sha256:54dc5c7d649e486bff7f5f8821050b800ae5cb454cd8496a9f93ce0047d07cf1'
PREFIX = '/api/agent-conversations/v1/rooms/09301130-2026-4000-8000-000000000001/agents/74686f75-6768-746b-686f-72616c000004'
TOKEN = 'Bearer Task9-synthetic-proxy-transport-token'
ORIGIN = 'http://localhost:8082'
LABEL = 'org.thoughtkhoral.ui-proxy-test'
BACKEND = r'''
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args): pass
    def handle_request(self):
        body=self.rfile.read(int(self.headers.get('Content-Length','0'))).decode()
        denied=self.path.startswith('/api/agent-conversations/v1/') and not self.headers.get('Authorization')
        value={'upstream':'Task9-synthetic-broker','method':self.command,'path':self.path,
               'authorization':self.headers.get('Authorization'),'origin':self.headers.get('Origin'),
               'upgrade':self.headers.get('Upgrade'),'connection':self.headers.get('Connection'),
               'contentType':self.headers.get('Content-Type'),'body':body}
        if denied:value['code']='authentication_required'
        data=json.dumps(value).encode()
        self.send_response(401 if denied else 200)
        self.send_header('Content-Type','application/json')
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Task9-Upstream','synthetic')
        self.send_header('Content-Length',str(len(data)))
        self.end_headers();self.wfile.write(data)
    do_GET=handle_request
    do_POST=handle_request
HTTPServer(('0.0.0.0',8080),Handler).serve_forever()
'''


def engine(*args, check=True):
    result = subprocess.run(['podman', *args], capture_output=True, text=True, timeout=45)
    if check and result.returncode:
        raise RuntimeError(f'podman {args[0]} failed: {result.stderr.strip()}')
    return result


class ProxyFixture:
    def __init__(self, args):
        self.args = args
        self.owner = f'{os.getpid()}-{uuid.uuid4().hex[:8]}'
        self.network = f'task9-ui-proxy-{self.owner}'
        self.backend = self.network + '-broker'
        self.ui = self.network + '-ui'
        self.network_id = None
        self.directory = None
        self.removed = []

    def __enter__(self):
        try:
            self.directory = tempfile.TemporaryDirectory(prefix='Task9-ui-proxy-')
            backend = Path(self.directory.name) / 'backend.py'
            backend.write_text(BACKEND)
            backend.chmod(0o644)
            self.network_id = engine('network', 'create', '--internal', '--label',
                                     f'{LABEL}={self.owner}', self.network).stdout.strip()
            observed = json.loads(engine('network', 'inspect', self.network_id).stdout)[0]
            assert observed['internal'] is True
            common = ['--detach', '--pull=never', '--network', self.network,
                      '--label', f'{LABEL}={self.owner}', '--read-only',
                      '--cap-drop=ALL', '--security-opt=no-new-privileges']
            engine('run', *common, '--name', self.backend,
                   '--network-alias', 'thought-khoral-room-gateway', '--user=10004:10004',
                   '--volume', f'{backend}:/opt/test/backend.py:ro',
                   '--entrypoint=python3', self.args.upstream_image, '/opt/test/backend.py')
            config = ['--volume', f'{self.args.config}:/etc/nginx/conf.d/default.conf:ro'] if self.args.config else []
            engine('run', *common, '--name', self.ui,
                   '--tmpfs=/tmp', '--tmpfs=/var/cache/nginx', '--tmpfs=/var/run',
                   '--publish', '127.0.0.1::8080', *config, self.args.image)
            published = engine('port', self.ui, '8080/tcp').stdout.strip()
            match = re.fullmatch(r'127\.0\.0\.1:(\d+)', published)
            assert match, 'test UI must have one exact loopback-only ephemeral port'
            self.port = int(match[1])
            deadline = time.monotonic() + 20
            while True:
                try:
                    status, headers, body = self.request('GET', '/ws')
                    if status == 200 and headers.get('x-task9-upstream') == 'synthetic':
                        break
                except (OSError, http.client.HTTPException):
                    pass
                if time.monotonic() > deadline:
                    raise RuntimeError('actual nginx/upstream did not become ready')
                time.sleep(0.1)
            engine('exec', self.ui, 'nginx', '-t')
            self.installed_config_sha256 = engine('exec', self.ui, 'sha256sum',
                '/etc/nginx/conf.d/default.conf').stdout.split()[0]
            return self
        except BaseException:
            self.cleanup()
            raise

    def request(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection('127.0.0.1', self.port, timeout=5)
        try:
            connection.request(method, path, body, headers or {})
            response = connection.getresponse()
            return response.status, {k.lower(): v for k, v in response.getheaders()}, response.read()
        finally:
            connection.close()

    def cleanup(self):
        pending = []
        previous = {number: signal.getsignal(number) for number in [signal.SIGTERM, signal.SIGINT]}
        for number in previous:
            signal.signal(number, lambda received, _: pending.append(received))
        try:
            self._cleanup()
        finally:
            for number, handler in previous.items():
                signal.signal(number, handler)
        if pending:
            raise KeyboardInterrupt(f'proxy cleanup completed after signal {pending[0]}')

    def _cleanup(self):
        errors = []
        for name in [self.ui, self.backend]:
            present = engine('container', 'exists', name, check=False)
            if present.returncode == 1:
                continue
            if present.returncode:
                errors.append(f'could not verify container cleanup: {name}')
                continue
            observed = json.loads(engine('inspect', name).stdout)[0]
            if observed['Config']['Labels'].get(LABEL) != self.owner:
                errors.append(f'refused unowned container {name}')
                continue
            try:
                engine('rm', '--force', observed['Id'])
                assert engine('container', 'exists', name, check=False).returncode == 1
                self.removed.append(name)
            except Exception as error:
                errors.append(str(error))
        network = self.network_id or self.network
        if network:
            present = engine('network', 'exists', network, check=False)
            if present.returncode == 0:
                observed = json.loads(engine('network', 'inspect', network).stdout)[0]
                if observed['labels'].get(LABEL) != self.owner:
                    errors.append('refused unowned network')
                else:
                    try:
                        engine('network', 'rm', observed['id'])
                        assert engine('network', 'exists', network, check=False).returncode == 1
                    except Exception as error:
                        errors.append(str(error))
            elif present.returncode != 1:
                errors.append('could not verify network cleanup')
        if self.directory and not errors:
            self.directory.cleanup()
        if errors:
            raise RuntimeError('; '.join(errors))

    def __exit__(self, *_):
        self.cleanup()


class ConversationProxy(unittest.TestCase):
    fixture = None

    def request_json(self, method, path, body=None, headers=None, status=200):
        code, received, raw = self.fixture.request(method, path, body, headers)
        self.assertEqual(code, status, f'{method} {path}: {raw[:100]!r}')
        self.assertTrue(received.get('content-type', '').startswith('application/json'),
                        f'conversation route returned {received.get("content-type")} instead of broker JSON')
        return received, json.loads(raw)

    def test_catalog_preserves_path_query_bearer_and_origin(self):
        _, value = self.request_json('GET', PREFIX + '/models?limit=2&cursor=fixture%2Bcursor',
                                     headers={'Authorization': TOKEN, 'Origin': ORIGIN})
        self.assertEqual(value['path'], PREFIX + '/models?limit=2&cursor=fixture%2Bcursor')
        self.assertEqual(value['authorization'], TOKEN)
        self.assertEqual(value['origin'], ORIGIN)

    def test_defaults_reaches_same_public_broker_prefix(self):
        _, value = self.request_json('GET', PREFIX + '/defaults', headers={'Authorization': TOKEN})
        self.assertEqual(value['path'], PREFIX + '/defaults')

    def test_broker_authentication_error_status_and_json_are_preserved(self):
        for endpoint in ['models', 'defaults']:
            with self.subTest(endpoint=endpoint):
                headers, value = self.request_json('GET', PREFIX + '/' + endpoint, status=401)
                self.assertEqual(value['code'], 'authentication_required')
                self.assertIn('no-store', headers.get('cache-control', ''))

    def test_public_post_preserves_method_body_and_content_type(self):
        _, value = self.request_json('POST', PREFIX + '/turns', body='{"fixture":"Task9-synthetic-only"}',
                                    headers={'Authorization': TOKEN, 'Content-Type': 'application/json'})
        self.assertEqual(value['method'], 'POST')
        self.assertEqual(value['body'], '{"fixture":"Task9-synthetic-only"}')
        self.assertEqual(value['contentType'], 'application/json')

    def test_websocket_path_and_upgrade_headers_are_retained(self):
        _, value = self.request_json('GET', '/ws?fixture=retained',
                                    headers={'Connection': 'Upgrade', 'Upgrade': 'websocket'})
        self.assertEqual(value['path'], '/ws?fixture=retained')
        self.assertEqual(value['upgrade'].lower(), 'websocket')
        self.assertEqual(value['connection'].lower(), 'upgrade')

    def test_static_app_still_loads(self):
        status, headers, body = self.fixture.request('GET', '/')
        self.assertEqual(status, 200)
        self.assertTrue(headers['content-type'].startswith('text/html'))
        self.assertIn(b'thought-khoral-app-module', body)

    def test_internal_workload_prefix_is_not_proxied(self):
        _, headers, _ = self.fixture.request('GET', '/internal/agent-conversations/v1/models')
        self.assertNotIn('x-task9-upstream', headers)


def immutable_image(value):
    if not re.fullmatch(r'sha256:[0-9a-f]{64}', value):
        raise argparse.ArgumentTypeError('an immutable local sha256 image ID is required')
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--image', required=True, type=immutable_image)
    parser.add_argument('--upstream-image', default=UPSTREAM_IMAGE, type=immutable_image)
    parser.add_argument('--config', type=lambda value: Path(value).resolve(strict=True))
    parser.add_argument('--evidence', type=Path)
    args = parser.parse_args()
    for image in [args.image, args.upstream_image]:
        engine('image', 'inspect', image)
    def interrupted(signum, _):
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        raise KeyboardInterrupt(f'proxy test interrupted by signal {signum}')
    signal.signal(signal.SIGTERM, interrupted)
    signal.signal(signal.SIGINT, interrupted)
    result = None
    with ProxyFixture(args) as fixture:
        ConversationProxy.fixture = fixture
        result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(ConversationProxy))
    evidence = {'kind': 'actual-nginx-synthetic-upstream', 'image': args.image,
                'harnessSha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                'configMode': 'mounted-candidate' if args.config else 'baked-image',
                'installedConfigSha256': fixture.installed_config_sha256,
                'tests': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors),
                'ownedResourcesRemoved': True, 'testNetworkInternal': True,
                'realCredentialsOrRuntimeStateMounted': False, 'providerCalls': 0}
    if args.evidence:
        with args.evidence.open('x') as output:
            os.chmod(args.evidence, 0o600)
            json.dump(evidence, output, indent=2)
            output.write('\n')
    print(json.dumps(evidence))
    return 0 if result.wasSuccessful() else 1


if __name__ == '__main__':
    raise SystemExit(main())
