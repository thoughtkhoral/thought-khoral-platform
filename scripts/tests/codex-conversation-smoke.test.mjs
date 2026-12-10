// SPDX-License-Identifier: Apache-2.0
import assert from 'node:assert/strict';
import { spawnSync, execFileSync } from 'node:child_process';
import { test } from 'node:test';
import { mkdtempSync, writeFileSync, rmSync, mkdirSync, symlinkSync, existsSync, readFileSync, renameSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const script = new URL('../smoke-codex-conversation.mjs', import.meta.url);

const mayaId = '11111111-1111-4111-8111-111111111111';
const leoId = '22222222-2222-4222-8222-222222222222';
const issuer = 'http://localhost:8081/realms/thought-khoral';
const epochSeconds = () => Math.floor(Date.now() / 1000);
const syntheticToken = (claims = {}) => 'synthetic.' + Buffer.from(JSON.stringify({
  sub: mayaId, n2n_role: 'human', iss: issuer, exp: epochSeconds() + 300, ...claims,
})).toString('base64url') + '.synthetic';

test('runner uses the same exact Podman JSON timestamp as the supervisor', async () => {
  const { readWorkerStart } = await import(script);
  const timestamp = '2026-11-30T21:37:54.058701267-05:00';
  const inspect = (program, args) => {
    assert.equal(program, 'podman');
    assert.deepEqual(args, ['inspect', '--format', '{{json .State.StartedAt}}', 'fixture-worker']);
    return JSON.stringify(timestamp);
  };
  assert.equal(readWorkerStart('fixture-worker', inspect), timestamp);
  assert.throws(() => readWorkerStart('fixture-worker', () => 'null'), /worker start time unavailable/);
});

function replaceToken(file, token, mode = 0o600) {
  writeFileSync(file + '.next', token, { mode, flag: 'wx' });
  renameSync(file + '.next', file);
}

test('live token binding waits for renewal and rereads replacements before each request', async t => {
  const dir = mkdtempSync(join(tmpdir(), 'Task9-token-renewal-'));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  const path = join(dir, 'human.jwt');
  replaceToken(path, syntheticToken({ exp: epochSeconds() + 5 }));
  const { bindLiveToken } = await import(script);
  const bound = bindLiveToken(path);
  assert.equal(bound.actorId, mayaId);
  const renewed = syntheticToken({ jti: 'renewed' });
  let prompts = 0;
  assert.equal(await bound.forRequest(async () => {
    prompts += 1;
    replaceToken(path, renewed);
  }), renewed);
  assert.equal(prompts, 1);

  const another = syntheticToken({ jti: 'next-request' });
  replaceToken(path, another);
  assert.equal(await bound.forRequest(() => assert.fail('Unexpected renewal prompt')), another);
});

test('live token binding rejects actor, issuer, role, permission, and expiry drift', async t => {
  const dir = mkdtempSync(join(tmpdir(), 'Task9-token-drift-'));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  const path = join(dir, 'human.jwt');
  replaceToken(path, syntheticToken());
  const { bindLiveToken } = await import(script);
  const bound = bindLiveToken(path);
  const shouldNotPrompt = () => assert.fail('Unexpected renewal prompt');

  replaceToken(path, syntheticToken({ sub: leoId }));
  await assert.rejects(bound.forRequest(shouldNotPrompt), /identity changed/);
  replaceToken(path, syntheticToken({ iss: 'http://localhost:8081/realms/other' }));
  await assert.rejects(bound.forRequest(shouldNotPrompt), /identity changed/);
  replaceToken(path, syntheticToken({ n2n_role: 'agent' }));
  await assert.rejects(bound.forRequest(shouldNotPrompt), /human room credentials/);
  replaceToken(path, syntheticToken(), 0o644);
  await assert.rejects(bound.forRequest(shouldNotPrompt), /owner-only/);
  replaceToken(path, syntheticToken({ exp: epochSeconds() - 1 }));
  let prompts = 0;
  await assert.rejects(bound.forRequest(async () => { prompts += 1; }), /fresh live token required/);
  assert.equal(prompts, 1);
});

test('live mode fails closed before any fixture starts without explicit operator opt-in', () => {
  const result = spawnSync(process.execPath, [script.pathname, '--live'], {
    encoding: 'utf8',
    env: { PATH: process.env.PATH },
  });
  assert.notEqual(result.status, 0);
  assert.match(result.stderr, /live verification requires --allow-live/);
});

test('help documents the provider-free and gated live modes', () => {
  const result = spawnSync(process.execPath, [script.pathname, '--help'], {
    encoding: 'utf8',
    env: { PATH: process.env.PATH },
  });
  assert.equal(result.status, 0, result.stderr);
  assert.match(result.stdout, /--fake/);
  assert.match(result.stdout, /--live --allow-live/);
});

test('live mode rejects a non-loopback broker origin before reading credentials or sending requests', () => {
  const directory = mkdtempSync(join(tmpdir(), 'Task9-live-guard-'));
  try {
    const packet = join(directory, 'packet.json');
    writeFileSync(packet, JSON.stringify({
      profileVersion: 'thought-khoral.agent-conversation.v1',
      activationApproved: true,
      providerCallsApproved: true,
      brokerOrigin: 'https://example.com',
    }), { mode: 0o600 });
    const result = spawnSync(process.execPath, [script.pathname, '--live', '--allow-live'], {
      encoding: 'utf8',
      env: { PATH: process.env.PATH, TASK9_LIVE_OPERATOR_PACKET: packet },
    });
    assert.notEqual(result.status, 0);
    assert.match(result.stderr, /brokerOrigin must be an exact loopback HTTP origin/);
  } finally { rmSync(directory, { recursive: true, force: true }); }
});

function privatePacket(directory) {
  const mayaTokenFile = join(directory, 'maya.jwt');
  const leoTokenFile = join(directory, 'leo.jwt');
  writeFileSync(mayaTokenFile, syntheticToken(), { mode: 0o600 });
  writeFileSync(leoTokenFile, syntheticToken({ sub: leoId }), { mode: 0o600 });
  return {
    profileVersion: 'thought-khoral.agent-conversation.v1', activationApproved: true, providerCallsApproved: true,
    brokerOrigin: 'http://127.0.0.1:1', roomId: '33333333-3333-4333-8333-333333333333',
    agentId: '74686f75-6768-746b-686f-72616c000004', workerContainer: 'Task9-never-contact',
    factCode: 'Task9-fact-12345678', correctionCode: 'Task9-correction-12345678',
    interveningCode: 'Task9-intervening-12345678', targetedCanary: 'Task9-canary-12345678',
    contractTag: 'thought-khoral-agent-conversation-v1.0.0', cliVersion: '0.160.0',
    workerImageDigest: 'sha256:2d8bfade27802f910cf68e832722c93b4a2acc2addb825711e1223617a4cd385',
    revisions: {
      platform: execFileSync('git', ['-C', new URL('../..', import.meta.url).pathname, 'rev-parse', 'HEAD'], { encoding: 'utf8' }).trim(),
      broker: 'fd05cb48b8508e7939f9cdf9df275742a06fc4f8', mediator: '6c3d96b4763871b9addc9bc7223e71ee7d38abd9',
      worker: 'b0d43ec2b5b0c8da035d4ccff754545132b978d4', ui: 'e51d67e9e1a986601df6b5e1acf68aaf7ae0870d',
    }, mayaTokenFile, leoTokenFile, evidenceFile: join(directory, 'evidence.json'),
  };
}

test('live operator packets reject reassigned fixture credentials before contacting Podman', t => {
  const directory = mkdtempSync(join(tmpdir(), 'Task9-reviewed-actors-'));
  t.after(() => rmSync(directory, { recursive: true, force: true }));
  const value = privatePacket(directory);
  value.fixtureActorIds = { maya: leoId, leo: mayaId };
  const packet = join(directory, 'operator.json');
  writeFileSync(packet, JSON.stringify(value), { mode: 0o600 });
  const contacted = join(directory, 'external-command');
  writeFileSync(join(directory, 'podman'), `#!/bin/sh\ntouch '${contacted}'\nexit 1\n`, { mode: 0o700 });
  const result = spawnSync(process.execPath, [script.pathname, '--live', '--allow-live'], {
    encoding: 'utf8', env: { PATH: `${directory}:${process.env.PATH}`, TASK9_LIVE_OPERATOR_PACKET: packet },
  });
  assert.notEqual(result.status, 0);
  assert.match(result.stderr, /initial credentials differ from the reviewed fixture identities/);
  assert.equal(existsSync(contacted), false);
  assert.equal(existsSync(value.evidenceFile), false);
});

for (const field of ['packet', 'mayaTokenFile', 'leoTokenFile', 'evidenceFile']) {
  for (const symlink of [false, true]) {
    test(`live rejects ${field} in another Git worktree${symlink ? ' through a symlinked parent' : ''} before external commands or writes`, () => {
      const directory = mkdtempSync(join(tmpdir(), 'Task9-private-guard-'));
      try {
        const repo = join(directory, 'other-repo');
        const worktree = join(directory, 'other-worktree');
        execFileSync('git', ['init', '-q', repo]);
        execFileSync('git', ['-C', repo, '-c', 'user.name=Task9', '-c', 'user.email=task9@example.invalid', 'commit', '--allow-empty', '-qm', 'synthetic']);
        execFileSync('git', ['-C', repo, 'worktree', 'add', '-q', '--detach', worktree]);
        const parent = symlink ? join(directory, 'alias') : worktree;
        if (symlink) symlinkSync(worktree, parent);
        const value = privatePacket(directory);
        let packet = join(directory, 'operator.json');
        if (field === 'packet') packet = join(parent, 'operator.json');
        else if (field === 'evidenceFile') value[field] = join(parent, 'missing-parent', 'evidence.json');
        else { value[field] = join(parent, 'human.jwt'); writeFileSync(value[field], 'Task9-invalid-token', { mode: 0o600 }); }
        writeFileSync(packet, JSON.stringify(value), { mode: 0o600 });
        const bin = join(directory, 'bin'); mkdirSync(bin);
        const contacted = join(directory, 'external-command');
        writeFileSync(join(bin, 'podman'), `#!/bin/sh\ntouch '${contacted}'\nexit 1\n`, { mode: 0o700 });
        const result = spawnSync(process.execPath, [script.pathname, '--live', '--allow-live'], {
          encoding: 'utf8', env: { PATH: `${bin}:${process.env.PATH}`, TASK9_LIVE_OPERATOR_PACKET: packet },
        });
        assert.notEqual(result.status, 0);
        assert.match(result.stderr, /outside all Git worktrees/);
        assert.equal(existsSync(contacted), false);
        assert.equal(existsSync(value.evidenceFile), false);
      } finally { rmSync(directory, { recursive: true, force: true }); }
    });
  }
}

test('live rejects an existing evidence file before commands and preserves its bytes', () => {
  const directory = mkdtempSync(join(tmpdir(), 'Task9-existing-evidence-'));
  try {
    const value = privatePacket(directory);
    writeFileSync(value.evidenceFile, 'Task9-original', { mode: 0o600 });
    const packet = join(directory, 'operator.json'); writeFileSync(packet, JSON.stringify(value), { mode: 0o600 });
    const result = spawnSync(process.execPath, [script.pathname, '--live', '--allow-live'], {
      encoding: 'utf8', env: { PATH: process.env.PATH, TASK9_LIVE_OPERATOR_PACKET: packet },
    });
    assert.notEqual(result.status, 0);
    assert.match(result.stderr, /evidenceFile must be a new file/);
    assert.equal(readFileSync(value.evidenceFile, 'utf8'), 'Task9-original');
  } finally { rmSync(directory, { recursive: true, force: true }); }
});

test('alternate failures retain only known safe codes, fail the gate, and never assert account denial', async () => {
  const runner = await import(script);
  assert.equal(typeof runner.alternateFailure, 'function', 'safe alternate failure projection is required');
  for (const code of ['authentication_required', 'timeout', 'invalid_task_input', 'forbidden', 'conversation_interrupted', 'execution_failed', 'session_unavailable', 'runtime_unavailable']) {
    const check = runner.alternateFailure({ accepted: { taskId: 'Task9-task' }, view: { state: 'failed', failure: { code, message: 'PRIVATE-CONTENT' } } });
    assert.deepEqual(check, { label: 'alternate-settings', taskId: 'Task9-task', state: 'failed', failure: { code }, accountAccess: 'unclassified', gate: 'failed' });
    assert.equal(JSON.stringify(check).includes('PRIVATE-CONTENT'), false);
  }
  const unknown = runner.alternateFailure({ accepted: { taskId: 'Task9-task' }, view: { state: 'failed', failure: { code: 'PRIVATE-CODE' } } });
  assert.equal(unknown.failure.code, 'unknown');
  assert.equal(unknown.accountAccess, 'unclassified');
});

test('completed usage distinguishes a current reading from unavailable telemetry', async () => {
  const { completedUsageStatus } = await import(script);
  const usage = {
    lastTotalTokens: 42, modelContextWindow: 1000,
    reportedAt: '2026-12-10T12:00:00Z', model: 'model-b', freshness: 'fresh',
  };
  const view = (snapshot, resultUsage = snapshot) => ({
    usage: snapshot, result: { usage: resultUsage },
    effectiveSettings: { model: 'model-a', reroutedModel: 'model-b' },
  });
  assert.equal(completedUsageStatus(view(usage)), 'fresh');
  assert.equal(completedUsageStatus(view(null)), 'unavailable');
  assert.equal(completedUsageStatus(view({ ...usage, freshness: 'unavailable', modelContextWindow: null })), 'unavailable');
  assert.equal(completedUsageStatus({ ...view(usage), effectiveSettings: { model: null, reroutedModel: null } }), 'unconfirmed');
  assert.throws(() => completedUsageStatus(view(undefined)), /usage evidence/);
  assert.throws(() => completedUsageStatus(view(usage, { ...usage, lastTotalTokens: 43 })), /usage evidence/);
  for (const invalid of [
    { freshness: 'stale' },
    { model: 'model-a' },
    { lastTotalTokens: -1 },
    { modelContextWindow: null },
    { freshness: 'unavailable' },
    { reportedAt: 'not-a-time' },
  ]) {
    assert.throws(() => completedUsageStatus(view({ ...usage, ...invalid })), /usage evidence/);
  }
});

test('alternate settings require confirmed execution on the original conversation', async () => {
  const { verifyAlternateSettings } = await import(script);
  const settings = { model: 'model-b', reasoningEffort: 'high' };
  const turn = (effectiveSettings, conversationId = 'original') => ({
    accepted: { conversationId },
    view: { effectiveSettings },
  });
  const confirmed = { ...settings, confirmation: 'confirmed', reroutedModel: null };
  assert.doesNotThrow(() => verifyAlternateSettings(turn(confirmed), 'original', settings));
  assert.throws(() => verifyAlternateSettings(turn(confirmed, 'different'), 'original', settings), /alternate settings/);
  for (const invalid of [
    { confirmation: 'unconfirmed' },
    { reasoningEffort: 'low' },
    { model: 'model-a' },
    { reroutedModel: 'model-a' },
  ]) {
    assert.throws(() => verifyAlternateSettings(turn({ ...confirmed, ...invalid }), 'original', settings), /alternate settings/);
  }
});
