#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
import importlib.util
from http.client import HTTPConnection
import json
from pathlib import Path
import threading
import unittest

path = Path(__file__).resolve().parents[2] / "proxy/pi-provider.py"
module = importlib.util.spec_from_file_location("pi_provider", path)
proxy = importlib.util.module_from_spec(module)
module.loader.exec_module(proxy)
MODEL = "rits/meta-models/Muse-Spark-Open-816B-A42B-NVFP4"
SECRET = "disposable-provider-credential"
REQUEST = {"model": MODEL, "stream": True,
           "messages": [{"role": "system", "content": "trusted instructions"},
                        {"role": "user", "content": "synthetic room context"}],
           "max_completion_tokens": 4096}
SSE = b'data: {"choices":[]}\n\ndata: [DONE]\n\n'


class Reply:
    def __init__(self, status):
        self.status = status
        self.pending = SSE

    def getheader(self, name, default=None):
        return "text/event-stream" if name.lower() == "content-type" else default

    def read1(self, _size):
        result, self.pending = self.pending, b""
        return result


class Connection:
    def __init__(self, calls, status):
        self.calls = calls
        self.status = status

    def request(self, method, path, body, headers):
        self.calls.append((method, path, json.loads(body), headers))

    def getresponse(self):
        return Reply(self.status)

    def close(self):
        pass


class ProxyTests(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.status = 200
        self.server = proxy.make_server(("127.0.0.1", 0), SECRET,
                                        lambda: Connection(self.calls, self.status))
        self.addCleanup(self.server.server_close)
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.server.shutdown)

    def send(self, path="/v1/chat/completions", body=REQUEST, method="POST", headers=None):
        client = HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)
        try:
            request_headers = {"content-type": "application/json"} | (headers or {})
            client.request(method, path, json.dumps(body).encode(), request_headers)
            response = client.getresponse()
            return response.status, response.read()
        finally:
            client.close()

    def test_fixed_request_adds_only_its_own_credential_and_streams(self):
        self.assertEqual(self.send(), (200, SSE))
        method, path, body, headers = self.calls[0]
        self.assertEqual((method, path), ("POST", "/v1/chat/completions"))
        self.assertEqual(body["model"], MODEL)
        self.assertEqual(body["messages"], REQUEST["messages"])
        self.assertEqual(headers["Authorization"], "Bearer " + SECRET)

    def test_rejects_alternate_route_tool_model_and_credential(self):
        for request in [
            {"path": "http://example.invalid/v1/chat/completions"},
            {"path": "/v1/chat/completions?redirect=yes"},
            {"method": "CONNECT"},
            {"body": REQUEST | {"model": "another-model"}},
            {"body": REQUEST | {"tools": [{"type": "function"}]}},
            {"body": REQUEST | {"max_completion_tokens": 5000}},
            {"headers": {"authorization": "Bearer worker-credential"}},
        ]:
            with self.subTest(request=request):
                self.assertEqual(self.send(**request)[0], 400)
        self.assertFalse(self.calls)

    def test_upstream_redirect_is_normalized_without_following(self):
        self.status = 307
        self.assertEqual(self.send(), (502, b""))
        self.assertEqual(len(self.calls), 1)


if __name__ == "__main__":
    unittest.main()
