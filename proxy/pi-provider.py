#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Fixed loopback EnMaaS reverse proxy for the admitted Pi worker."""
from contextlib import closing
import http.client
import http.server
import json
import os
from pathlib import Path
import re
import socket
import ssl
import sys
import threading
import time

LISTEN = ("127.0.0.1", 3128)
UPSTREAM = "api.enmaas.devshift.net"
PATH = "/v1/chat/completions"
MODEL = "rits/meta-models/Muse-Spark-Open-816B-A42B-NVFP4"
MAX_REQUEST = 131_072
MAX_RESPONSE = 1_048_576
MAX_SECONDS = 120


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON field")
        result[key] = value
    return result


def closed_body(raw):
    value = json.loads(raw, object_pairs_hook=unique_object)
    if not isinstance(value, dict) or value.get("model") != MODEL or value.get("stream") is not True:
        raise ValueError("wrong model or transport")
    fields = {"model", "messages", "stream", "max_tokens", "max_completion_tokens", "store", "stream_options"}
    if value.keys() - fields:
        raise ValueError("unsupported request field")
    messages = value.get("messages")
    if not isinstance(messages, list) or len(messages) != 2 or any(
        not isinstance(message, dict) or set(message) != {"role", "content"} or
        message["role"] != role or not isinstance(message["content"], str)
        for message, role in zip(messages, ("system", "user"))
    ):
        raise ValueError("expected system and user text")
    token_fields = value.keys() & {"max_tokens", "max_completion_tokens"}
    if len(token_fields) > 1:
        raise ValueError("ambiguous token cap")
    cap_field = next(iter(token_fields), "max_completion_tokens")
    cap = value.get(cap_field, 4096)
    if type(cap) is not int or not 1 <= cap <= 4096:
        raise ValueError("invalid token cap")
    value[cap_field] = cap
    if value.get("store", False) is not False or (
        "stream_options" in value
        and (not isinstance(value["stream_options"], dict)
             or set(value["stream_options"]) != {"include_usage"}
             or value["stream_options"]["include_usage"] is not True)
    ):
        raise ValueError("invalid streaming settings")
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    slots = threading.BoundedSemaphore(4)

    def handle_error(self, _request, _client_address):
        pass


class Handler(http.server.BaseHTTPRequestHandler):
    timeout = 5

    def log_message(self, *_args):
        pass

    def answer(self, status):
        self.close_connection = True
        self.send_response(status)
        self.send_header("Content-Length", "0")
        self.send_header("Connection", "close")
        self.end_headers()

    def do_GET(self):
        self.answer(200 if self.path == "/health" else 400)

    def do_CONNECT(self):
        self.answer(400)

    def do_POST(self):
        if self.path != PATH or any(
            key in self.headers for key in ("Transfer-Encoding", "Authorization", "Proxy-Authorization", "Expect")
        ):
            self.answer(400)
            return
        lengths = self.headers.get_all("Content-Length", [])
        types = self.headers.get_all("Content-Type", [])
        if len(lengths) != 1 or not re.fullmatch(r"[0-9]{1,6}", lengths[0]) or types != ["application/json"]:
            self.answer(400)
            return
        size = int(lengths[0])
        if not 0 < size <= MAX_REQUEST:
            self.answer(413)
            return
        if not self.server.slots.acquire(blocking=False):
            self.answer(503)
            return
        try:
            try:
                body = self.rfile.read(size)
                if len(body) != size:
                    raise ValueError("incomplete request")
                data = closed_body(body)
            except (OSError, ValueError, UnicodeError, RecursionError):
                self.answer(400)
                return
            self.forward(data)
        finally:
            self.server.slots.release()

    def forward(self, data):
        started = False
        try:
            deadline = time.monotonic() + MAX_SECONDS
            with closing(self.server.connect()) as upstream:
                upstream.request("POST", PATH, data, {
                    "Authorization": "Bearer " + self.server.provider_secret,
                    "Content-Type": "application/json",
                    "Accept": "text/event-stream",
                })
                reply = upstream.getresponse()
                kind = reply.getheader("Content-Type", "")
                if reply.status != 200 or kind.split(";", 1)[0].strip().lower() != "text/event-stream":
                    self.answer(502)
                    return
                self.close_connection = True
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Connection", "close")
                self.end_headers()
                started = True
                remaining = MAX_RESPONSE
                while remaining > 0 and time.monotonic() < deadline:
                    chunk = reply.read1(min(16_384, remaining))
                    if not chunk:
                        return
                    self.wfile.write(chunk)
                    self.wfile.flush()
                    remaining -= len(chunk)
        except (OSError, ValueError, http.client.HTTPException):
            if not started:
                self.answer(502)


def make_server(address, secret, connect):
    if not re.fullmatch(r"[\x21-\x7e]{16,4096}", secret):
        raise ValueError("invalid provider credential")
    server = Server(address, Handler)
    server.provider_secret = secret
    server.connect = connect
    return server


def proxy_health():
    with closing(http.client.HTTPConnection(*LISTEN, timeout=1)) as client:
        client.request("GET", "/health")
        return client.getresponse().status == 200


def main():
    if sys.argv[1:] == ["--health"]:
        raise SystemExit(0 if proxy_health() else 1)
    if len(sys.argv) != 1:
        raise SystemExit(2)
    secret = Path(os.environ.get("THOUGHT_KHORAL_PI_PROVIDER_SECRET_FILE", "/run/secrets/pi-provider")).read_text().rstrip("\n")
    context = ssl.create_default_context()
    with make_server(LISTEN, secret,
                     lambda: http.client.HTTPSConnection(UPSTREAM, 443, context=context, timeout=15)) as server:
        server.serve_forever()


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError):
        raise SystemExit("Pi provider proxy unavailable")
