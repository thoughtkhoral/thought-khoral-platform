import { spawnSync } from 'node:child_process';
import { randomBytes, randomUUID } from 'node:crypto';
import { chmodSync, lstatSync, readFileSync, writeFileSync } from 'node:fs';
import { isAbsolute, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const platform = fileURLToPath(new URL('../', import.meta.url));
const [command] = process.argv.slice(2);
if (!['up', 'down', 'ps', 'config'].includes(command) || process.argv.length !== 3) {
  throw new Error('Usage: node scripts/multi-agent-compose.mjs up|down|ps|config');
}
const directory = process.env.THOUGHT_KHORAL_MULTI_AGENT_RUN_DIR ?? '';
if (!isAbsolute(directory)) throw new Error('Set THOUGHT_KHORAL_MULTI_AGENT_RUN_DIR to an absolute private directory.');
const stat = lstatSync(directory);
if (!stat.isDirectory() || stat.uid !== process.getuid() || (stat.mode & 0o077) !== 0) {
  throw new Error('The rehearsal directory must be private and owned by the current user.');
}

const env = { ...process.env };
const imageKeys = ['POSTGRES', 'ROOM_GATEWAY', 'AGENT_GATEWAY', 'BRIEF_AGENT', 'REFERENCE_AGENT', 'WORKSPACE_UI'];
const imagePins = imageKeys.map((key) => {
  const variable = `THOUGHT_KHORAL_MULTI_AGENT_${key}_IMAGE`;
  const value = env[variable] ?? '';
  if (!/^(?:[^\s@]+@)?sha256:[0-9a-f]{64}$/.test(value)) {
    throw new Error(`${variable} must identify an immutable local image ID or a repository digest.`);
  }
  return value;
});
if (new Set(imagePins).size !== imagePins.length) throw new Error('Each component requires its own image.');

const fixtureFile = join(directory, 'profile.json');
let fixture;
try {
  fixture = JSON.parse(readFileSync(fixtureFile, 'utf8'));
} catch (error) {
  if (error.code !== 'ENOENT' || !['up', 'config'].includes(command)) throw error;
  const credential = () => randomBytes(32).toString('hex');
  fixture = {
    roomId: randomUUID(),
    briefId: randomUUID(),
    briefSecret: credential(),
    referenceSecret: credential(),
    gatewaySecret: credential(),
  };
  writeFileSync(fixtureFile, JSON.stringify(fixture, null, 2), { flag: 'wx', mode: 0o600 });
}

const project = `thought-khoral-multi-${fixture.roomId.slice(0, 8)}`;
const referenceId = '74686f75-6768-746b-686f-72616c000003';
const ui = 'http://localhost:18082';
const realmPath = join(directory, 'realm.json');
const realm = JSON.parse(readFileSync(join(platform, 'keycloak/thought-khoral-dev-realm.json'), 'utf8'));
const workspace = realm.clients.find((client) => client.clientId === 'thought-khoral-workspace');
const workload = realm.clients.find((client) => client.clientId === 'thought-khoral-agent-gateway');
const humans = realm.users.filter((user) => ['alice', 'bob'].includes(user.username)).map((user) => user.id);
if (!workspace || !workload || humans.length !== 2) throw new Error('The fixture realm is missing its workspace, workload, or two humans.');
Object.assign(workspace, { rootUrl: ui, baseUrl: `${ui}/`, redirectUris: [`${ui}/*`], webOrigins: [ui] });
workload.secret = fixture.gatewaySecret;
if (['up', 'config'].includes(command)) {
  // Keycloak runs under a different UID. Only the mount can access this leaf;
  // its parent directory keeps the fixture secret private on the host.
  writeFileSync(realmPath, JSON.stringify(realm), { mode: 0o644 });
  chmodSync(realmPath, 0o644);
}

Object.assign(env, {
  THOUGHT_KHORAL_PLATFORM_ROOT: platform,
  THOUGHT_KHORAL_POSTGRES_PORT: '15432',
  THOUGHT_KHORAL_KEYCLOAK_PORT: '18081',
  THOUGHT_KHORAL_GATEWAY_PORT: '18080',
  THOUGHT_KHORAL_UI_PORT: '18082',
  THOUGHT_KHORAL_EGRESS_NAME: `${project}-egress`,
  THOUGHT_KHORAL_NETWORK_NAME: `${project}-network`,
  THOUGHT_KHORAL_POSTGRES_VOLUME: `${project}-postgres`,
  THOUGHT_KHORAL_MULTI_AGENT_REALM: realmPath,
  THOUGHT_KHORAL_MULTI_AGENT_BRIEF_ID: fixture.briefId,
  THOUGHT_KHORAL_MULTI_AGENT_BRIEF_SECRET: fixture.briefSecret,
  THOUGHT_KHORAL_MULTI_AGENT_REFERENCE_SECRET: fixture.referenceSecret,
  THOUGHT_KHORAL_MULTI_AGENT_GATEWAY_SECRET: fixture.gatewaySecret,
  THOUGHT_KHORAL_MULTI_AGENT_ADMISSIONS_JSON: JSON.stringify([
    { roomId: fixture.roomId, agentId: fixture.briefId, requesterIds: humans, skills: ['publish-brief', 'request-summary'] },
    { roomId: fixture.roomId, agentId: referenceId, requesterIds: humans, skills: ['summarize-context'] },
  ]),
  THOUGHT_KHORAL_MULTI_AGENT_DELEGATIONS_JSON: JSON.stringify([
    { roomId: fixture.roomId, sourceAgentId: fixture.briefId, targetAgentId: referenceId },
  ]),
});

function run(executable, args) {
  const result = spawnSync(executable, args, { cwd: platform, env, stdio: 'inherit' });
  if (result.error) throw result.error;
  if (result.status !== 0) process.exit(result.status ?? 1);
}

if (command === 'up') {
  for (const image of imagePins) run('podman', ['image', 'exists', image]);
  run('podman', ['volume', 'create', '--ignore', env.THOUGHT_KHORAL_POSTGRES_VOLUME]);
}
const args = ['--parallel', '1', '-p', project, '-f', 'compose.yaml', '-f', 'compose.multi-agent.yaml'];
if (command === 'up') args.push('up', '--detach', '--no-build');
else if (command === 'config') args.push('config', '--services');
else args.push(command);
run('podman-compose', args);
if (['up', 'config'].includes(command)) {
  console.log(`Fixture room: ${ui}/?room=${fixture.roomId}`);
  console.log(`Compose project: ${project}`);
}
