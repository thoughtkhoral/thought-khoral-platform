// SPDX-License-Identifier: Apache-2.0
import { spawn } from 'node:child_process';
import { timingSafeEqual } from 'node:crypto';
import { once } from 'node:events';
import { mkdtemp, rm } from 'node:fs/promises';
import { createServer } from 'node:http';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

import { MAX_INPUT, TASK_ID, binding, terminal, validInput } from './protocol.mjs';
import { openReceipts } from './receipts.mjs';

const TURN_EXECUTABLE = fileURLToPath(new URL('./turn.mjs', import.meta.url));
const MAX_TURN_MS = 122_000;
const KILL_GRACE_MS = 1000;
const failed = code => ({ status: 'failed', code });

async function execute(input, proxy, signal) {
  const scratch = await mkdtemp(join(tmpdir(), 'pi-room-turn-'));
  try {
    if (signal.aborted) return failed('interrupted');
    const remaining = Date.parse(input.expiresAt) - Date.now();
    if (remaining <= 0) return failed('timeout');
    const child = spawn(process.execPath, [TURN_EXECUTABLE], {
      cwd: scratch, env: { HOME: scratch, TMPDIR: scratch, PI_CODING_AGENT_DIR: scratch },
      stdio: ['pipe', 'pipe', 'ignore'],
    });
    let forced;
    let reason;
    function stop(code) {
      if (reason) return;
      reason = code;
      child.kill('SIGTERM');
      forced = setTimeout(() => child.kill('SIGKILL'), KILL_GRACE_MS);
    }
    const timer = setTimeout(() => stop('timeout'), remaining);
    const interrupt = () => stop('interrupted');
    signal.addEventListener('abort', interrupt, { once: true });
    if (signal.aborted) interrupt();

    const chunks = [];
    let size = 0;
    child.stdout.on('data', chunk => {
      size += chunk.length;
      if (size > MAX_INPUT) stop('invalid_response');
      else chunks.push(chunk);
    });
    child.stdin.on('error', () => {});
    child.stdin.end(JSON.stringify({ input, proxy: proxy.href }));

    try {
      const [code] = await once(child, 'close');
      if (reason) return failed(reason);
      if (code !== 0) return failed('interrupted');
      if (Date.parse(input.expiresAt) <= Date.now()) return failed('timeout');
      return JSON.parse(Buffer.concat(chunks).toString('utf8'));
    } catch {
      return failed('invalid_response');
    } finally {
      clearTimeout(timer);
      clearTimeout(forced);
      signal.removeEventListener('abort', interrupt);
    }
  } finally {
    await rm(scratch, { recursive: true, force: true });
  }
}

async function readInput(request) {
  if (request.headers['content-type'] !== 'application/json') return null;
  const buffers = [];
  let length = 0;
  for await (const bytes of request.iterator({ destroyOnReturn: false })) {
    length += bytes.length;
    if (length > MAX_INPUT) {
      request.resume();
      return null;
    }
    buffers.push(bytes);
  }
  try {
    return JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(Buffer.concat(buffers)));
  } catch {
    return null;
  }
}

function send(response, status, body) {
  response.setHeader('cache-control', 'no-store');
  if (body !== undefined) response.setHeader('content-type', 'application/json');
  response.writeHead(status);
  response.end(body === undefined ? undefined : JSON.stringify(body));
}

export async function startWorker({ stateDirectory, token, proxy, port = 9093, host = '0.0.0.0' }) {
  if (typeof token !== 'string' || !/^[\x21-\x7e]{16,256}$/.test(token)) throw new Error('Invalid worker bearer');
  if (proxy.origin !== 'http://127.0.0.1:' + proxy.port || proxy.pathname !== '/v1/' ||
      proxy.username || proxy.password || proxy.search || proxy.hash) throw new Error('Invalid local proxy origin');

  const expected = Buffer.from('Bearer ' + token);
  const receipts = openReceipts(stateDirectory);
  let active;
  let closing = false;
  let healthy = true;
  const shutdown = new AbortController();

  async function handle(request, response) {
    if (request.method === 'GET' && request.url === '/health') return send(response, healthy ? 204 : 503);
    const auth = request.headersDistinct.authorization;
    const actual = Buffer.from(auth?.[0] ?? '');
    if (request.headersDistinct.origin || auth?.length !== 1 || actual.length !== expected.length ||
        !timingSafeEqual(expected, actual)) return send(response, 401);
    if (!healthy || closing) return send(response, 503);
    if (request.method === 'GET' && request.url.startsWith('/v1/receipts/')) {
      const id = request.url.slice('/v1/receipts/'.length);
      if (!TASK_ID.test(id)) return send(response, 404);
      const prior = receipts.get(id);
      if (!prior) return send(response, 404);
      return prior.result ? send(response, 200, JSON.parse(prior.result)) : send(response, 202);
    }
    if (request.method !== 'POST' || request.url !== '/v1/turns') return send(response, 404);
    const input = await readInput(request);
    if (!validInput(input)) return send(response, 400);
    if (closing) return send(response, 503);
    const taskBinding = binding(input);
    const prior = receipts.get(input.taskId);
    if (prior) {
      if (prior.binding !== JSON.stringify(taskBinding)) return send(response, 409);
      return prior.result ? send(response, 200, JSON.parse(prior.result)) : send(response, 202);
    }
    const remaining = Date.parse(input.expiresAt) - Date.now();
    if (remaining <= 0) return send(response, 410);
    if (remaining > MAX_TURN_MS) return send(response, 400);
    if (active) return send(response, 503);

    // Commit intent before starting a subprocess. Terminal receipt replays
    // never start inference after a process restart or lost HTTP response.
    receipts.reserve(taskBinding);
    active = execute(input, proxy, shutdown.signal)
      .catch(() => failed('interrupted'))
      .then(outcome => receipts.complete(input.taskId, terminal(taskBinding, outcome)))
      .catch(() => { healthy = false; })
      .finally(() => { active = undefined; });
    return send(response, 202);
  }

  const server = createServer({
    headersTimeout: 5000, requestTimeout: 8000, connectionsCheckingInterval: 1000, maxHeaderSize: 8192,
  }, (request, response) => {
    handle(request, response).catch(() => {
      if (!response.headersSent) send(response, 503);
      else response.destroy();
    });
  });
  try {
    server.listen(port, host);
    await once(server, 'listening');
  } catch (error) {
    receipts.close();
    throw error;
  }
  return {
    port: server.address().port,
    async close() {
      if (closing) return;
      closing = true;
      shutdown.abort();
      const closed = once(server, 'close');
      server.close();
      server.closeAllConnections();
      await active;
      await closed;
      receipts.close();
    },
  };
}
