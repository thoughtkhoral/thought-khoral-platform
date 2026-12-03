#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Verify the real proxy harness removes owned resources across interruptions."""
import argparse
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time

LABEL = 'org.thoughtkhoral.ui-proxy-test'
HARNESS = Path(__file__).with_name('ui-conversation-proxy.py')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--image', required=True)
    parser.add_argument('--config', type=lambda p: Path(p).resolve(strict=True))
    parser.add_argument('--stage', choices=['startup', 'cleanup', 'both'], default='both')
    parser.add_argument('--evidence', type=Path)
    args = parser.parse_args()
    podman = shutil.which('podman')
    if not podman:
        parser.error('podman is required')

    def engine(*argv):
        return subprocess.check_output([podman, *argv], text=True, stderr=subprocess.PIPE, timeout=45)

    results = []
    stages = ['startup', 'cleanup'] if args.stage == 'both' else [args.stage]
    for stage in stages:
        for signal_name, number in [('SIGTERM', signal.SIGTERM), ('SIGINT', signal.SIGINT)]:
            with tempfile.TemporaryDirectory(prefix='Task9-proxy-interruption-') as directory:
                directory = Path(directory)
                owner_file = directory / 'owner.json'
                marker = directory / 'cleanup-entered'
                shim = directory / 'podman'
                # Slow only the first removal to deterministically signal normal
                # teardown. Every engine operation still uses the real binary.
                shim.write_text(f'''#!{sys.executable}
import json,os,sys,time
from pathlib import Path
a=sys.argv[1:];owner=Path({str(owner_file)!r});marker=Path({str(marker)!r})
if a[:2]==['network','create']:
    value=a[a.index('--label')+1].split('=',1)[1]
    temporary=owner.with_suffix('.tmp');temporary.write_text(json.dumps(value));temporary.replace(owner)
if a[:2]==['rm','--force'] and not marker.exists():
    marker.touch();time.sleep(1)
os.execv({podman!r},[{podman!r},*a])
''')
                shim.chmod(0o700)
                argv = [sys.executable, str(HARNESS), '--image', args.image]
                if args.config:
                    argv += ['--config', str(args.config)]
                log = directory / 'child.log'
                with log.open('w') as output:
                    child = subprocess.Popen(argv, stdout=output, stderr=subprocess.STDOUT,
                        env={**os.environ, 'PATH': str(directory) + os.pathsep + os.environ['PATH']})
                    owner = None

                    def owned():
                        if owner is None:
                            return [], []
                        select = f'label={LABEL}={owner}'
                        containers = json.loads(engine('ps', '-a', '--filter', select, '--format', 'json'))
                        networks = json.loads(engine('network', 'ls', '--filter', select, '--format', 'json'))
                        return containers, networks

                    try:
                        deadline = time.monotonic() + 30
                        observed = False
                        while child.poll() is None and time.monotonic() < deadline:
                            if owner_file.exists():
                                owner = json.loads(owner_file.read_text())
                            if (stage == 'cleanup' and marker.exists()) or (stage == 'startup' and owned()[1]):
                                observed = True
                                child.send_signal(number)
                                break
                            time.sleep(.02)
                        if not observed:
                            raise RuntimeError(f'{stage}: signal boundary was not reached')
                        code = child.wait(timeout=60)
                        # Let an already-issued removal finish before inspecting.
                        time.sleep(1.2)
                        containers, networks = owned()
                        results.append({'stage': stage, 'signal': signal_name, 'exitCode': code,
                                        'ownedResourcesRemaining': len(containers) + len(networks)})
                    finally:
                        if child.poll() is None:
                            child.send_signal(signal.SIGTERM)
                            child.wait(timeout=60)
                        # This test driver cleans its exact captured owner even
                        # when the harness regression is intentionally failing.
                        containers, networks = owned()
                        for container in containers:
                            engine('rm', '--force', container['Id'])
                        for network in networks:
                            engine('network', 'rm', network['id'])
                        assert owned() == ([], []), 'driver cleanup incomplete'
    if args.evidence:
        with args.evidence.open('x') as output:
            json.dump(results, output, indent=2)
            output.write('\n')
    print(json.dumps(results, indent=2))
    return 0 if all(r['exitCode'] != 0 and r['ownedResourcesRemaining'] == 0 for r in results) else 1


if __name__ == '__main__':
    raise SystemExit(main())
