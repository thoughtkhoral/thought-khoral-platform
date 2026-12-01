import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { createHash, randomUUID } from 'node:crypto';
import { once } from 'node:events';
import { mkdtemp, rm } from 'node:fs/promises';
import { createServer } from 'node:http';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';

import { startWorker } from '../src/server.mjs';

const agentId = '74686f75-6768-746b-686f-72616c000005';
const modelId = 'rits/meta-models/Muse-Spark-Open-816B-A42B-NVFP4';
const profileVersion = 'thought-khoral.room-text-turn.v1';
const token = 'fixture-worker-bearer-secret';
const clean = (value) => Array.isArray(value) ? value.map(clean) :
  value && typeof value === 'object' ? Object.fromEntries(Object.keys(value).sort()
    .map(key => [key, clean(value[key])])) : value;

function input(text, lifetime = 20_000) {
  const eventId = randomUUID(), authorId = randomUUID();
  return bind({ profileVersion, agentId, taskId: randomUUID(), roomId: randomUUID(),
    requesterId: authorId, triggerEventId: eventId, revision: 1, expiresAt: new Date(Date.now() + lifetime).toISOString(),
    entries: [{ eventId, sequence: 1, authorId, authorRole: 'human', text }], decisions: [] });
}
function bind(value) {
  delete value.contextDigest;
  return { ...value, contextDigest: createHash('sha256').update(JSON.stringify(clean(value))).digest('hex') };
}

async function fixture(t, firstProcess = false) {
  const directory = await mkdtemp(join(tmpdir(), 'pi-worker-test-'));
  t.after(() => rm(directory, { recursive: true, force: true }));
  const requests = [];
  const provider = createServer(async (req, res) => {
    let json = '';
    for await (const bytes of req) json += bytes;
    const body = JSON.parse(json);
    requests.push({ path: req.url, auth: req.headers.authorization, body });
    const prompt = JSON.stringify(body.messages.at(-1));
    if (prompt.includes('provider error')) {
      res.writeHead(503, { 'content-type': 'application/json' }).end('{"error":{"message":"mock unavailable"}}');
      return;
    }
    res.writeHead(200, { 'content-type': 'text/event-stream' });
    const emit = (delta, finish_reason = null) => res.write('data: ' + JSON.stringify({
      id: 'fixture', object: 'chat.completion.chunk', created: 1, model: modelId,
      choices: [{ index: 0, delta, finish_reason }],
    }) + '\n\n');
    if (prompt.includes('pending stream')) {
      emit({ role: 'assistant', content: 'Incomplete' });
      return;
    }
    if (prompt.includes('returned tool')) {
      emit({ role: 'assistant', tool_calls: [{ index: 0, id: '1', type: 'function',
        function: { name: 'unavailable_tool', arguments: '{}' } }] });
      emit({}, 'tool_calls');
    } else {
      emit({ role: 'assistant', content: 'Pi fixture ' });
      emit({ content: 'reply' });
      emit({}, 'stop');
    }
    res.end('data: [DONE]\n\n');
  });
  provider.listen(0, '127.0.0.1');
  await once(provider, 'listening');
  t.after(() => { provider.closeAllConnections(); provider.close(); });
  let worker;
  let processHandle;
  const proxy = 'http://127.0.0.1:' + provider.address().port + '/v1/';
  async function start(external = false) {
    const config = { stateDirectory: directory, token, port: 0, host: '127.0.0.1' };
    if (!external) {
      worker = await startWorker({ ...config, proxy: new URL(proxy) });
      return;
    }
    const module = new URL('../src/server.mjs', import.meta.url).href;
    const child = spawn(process.execPath, ['--input-type=module', '-e', `
      import { startWorker } from ${JSON.stringify(module)};
      const worker = await startWorker({ ...${JSON.stringify(config)}, proxy: new URL(${JSON.stringify(proxy)}) });
      console.log(worker.port);
      process.on('SIGTERM', () => worker.close());
    `], { env: { ...process.env, TMPDIR: directory }, stdio: ['ignore', 'pipe', 'ignore'] });
    processHandle = child;
    const exited = once(child, 'exit');
    const port = await Promise.race([
      once(child.stdout, 'data').then(([data]) => Number(data.toString().trim())),
      exited.then(() => { throw new Error('Worker fixture process exited before readiness'); }),
    ]);
    worker = { port, close: async (signal = 'SIGTERM') => { child.kill(signal); await exited; } };
  }
  await start(firstProcess);
  t.after(async () => worker?.close());
  return {
    requests, start, close: async () => { await worker.close(); worker = undefined; },
    crash: async () => { assert.ok(processHandle); await worker.close('SIGKILL'); worker = undefined; },
    call: (path, value, bearer = token) => fetch('http://127.0.0.1:' + worker.port + path, {
      method: value ? 'POST' : 'GET',
      headers: { authorization: 'Bearer ' + bearer, ...(value ? { 'content-type': 'application/json' } : {}) },
      body: value ? JSON.stringify(value) : undefined,
    }),
  };
}

async function terminal(f, taskId) {
  for (let attempts = 0; attempts < 100; attempts++) {
    const response = await f.call('/v1/receipts/' + taskId);
    if (response.status === 200) return response.json();
    assert.equal(response.status, 202);
    await new Promise(resolve => setTimeout(resolve, 50));
  }
  assert.fail('receipt did not become terminal');
}

test('runs one real SDK text turn, recovers the receipt after restart and rejects changed input', async t => {
  const f = await fixture(t);
  const turn = input('fixture request one');
  assert.equal((await f.call('/v1/turns', turn, 'wrong-key')).status, 401);
  assert.equal((await f.call('/v1/turns', { ...turn, contextDigest: '0'.repeat(64) })).status, 400);
  assert.equal((await f.call('/v1/turns', turn)).status, 202);
  const result = await terminal(f, turn.taskId);
  assert.equal(result.text, 'Pi fixture reply');
  assert.equal(result.contextDigest, turn.contextDigest);
  assert.equal(f.requests.length, 1);
  assert.equal(f.requests[0].path, '/v1/chat/completions');
  assert.equal(f.requests[0].auth, undefined);
  assert.equal(f.requests[0].body.model, modelId);
  assert.equal(f.requests[0].body.tools?.length ?? 0, 0);

  await f.close();
  await f.start();
  assert.deepEqual(await (await f.call('/v1/turns', turn)).json(), result);
  assert.equal((await f.call('/v1/turns', bind({ ...turn, roomId: randomUUID() }))).status, 409);
  assert.equal(f.requests.length, 1);

  const next = input('independent request two');
  assert.equal((await f.call('/v1/turns', next)).status, 202);
  assert.equal((await terminal(f, next.taskId)).status, 'completed');
  assert.equal(f.requests.length, 2);
  assert.ok(!JSON.stringify(f.requests[1].body).includes('fixture request one'));
});

test('ignores expired new work, persists provider failures and blocks returned tools', async t => {
  const f = await fixture(t);
  assert.equal((await f.call('/v1/turns', input('never sent', -1000))).status, 410);
  assert.equal(f.requests.length, 0);
  for (const [text, code] of [['provider error', 'provider_unavailable'], ['returned tool', 'invalid_response']]) {
    const turn = input(text);
    assert.equal((await f.call('/v1/turns', turn)).status, 202);
    const result = await terminal(f, turn.taskId);
    assert.equal(result.status, 'failed');
    assert.equal(result.code, code);
    assert.ok(!('text' in result));
  }
  assert.equal(f.requests.length, 2);
});

test('stalled output times out without persisting a partial reply', async t => {
  const f = await fixture(t);
  const turn = input('pending stream', 2500);
  assert.equal((await f.call('/v1/turns', turn)).status, 202);
  const result = await terminal(f, turn.taskId);
  assert.equal(result.code, 'timeout');
  assert.ok(!('text' in result));
  assert.equal(f.requests.length, 1);
});

test('a killed worker recovers the uncertain receipt without repeating the provider call', async t => {
  const f = await fixture(t, true);
  const turn = input('pending stream', 3600);
  assert.equal((await f.call('/v1/turns', turn)).status, 202);
  for (let attempts = 0; f.requests.length === 0 && attempts < 60; attempts++) {
    await new Promise(resolve => setTimeout(resolve, 35));
  }
  assert.equal(f.requests.length, 1);
  await f.crash();
  await f.start();
  const receipt = await terminal(f, turn.taskId);
  assert.equal(receipt.code, 'interrupted');
  assert.deepEqual(await (await f.call('/v1/turns', turn)).json(), receipt);
  assert.equal(f.requests.length, 1);
});
