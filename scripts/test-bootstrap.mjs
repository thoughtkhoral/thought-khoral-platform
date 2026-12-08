import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const bootstrapPath = fileURLToPath(
  new URL('../ui/thought-khoral-bootstrap.js', import.meta.url),
);
const source = readFileSync(bootstrapPath, 'utf8');

const requiredMarkers = [
  'thoughtKhoralWorkspace',
  'session.authenticate',
  'thought-khoral.oidc.tokens',
  "roomId: pageUrl.searchParams.get('room') ?? undefined",
  'onEnterRoom',
  'onLeaveRoom',
];
const missingMarkers = requiredMarkers.filter((marker) => !source.includes(marker));
if (missingMarkers.length > 0) {
  throw new Error(`bootstrap is missing required markers: ${missingMarkers.join(', ')}`);
}

if (source.includes('10000000-0000-4000-8000-000000000001')) {
  throw new Error('bootstrap contains the hardcoded retained-room fallback');
}

if (source.includes('room.join')) {
  throw new Error('bootstrap must not join a room during module evaluation');
}

const oidcLoader = source.slice(
  source.indexOf('async function readLocalKeycloakOrigin'),
  source.indexOf('function encodeBase64Url'),
);
for (const [response, expected] of [
  [{ ok: false }, 'http://localhost:8081'],
  [{ ok: true, json: async () => ({ keycloakOrigin: 'http://localhost:18081' }) }, 'http://localhost:18081'],
  [{ ok: true, json: async () => ({ keycloakOrigin: 'http://localhost:18081/other' }) }, 'http://localhost:8081'],
  [{ ok: true, json: async () => ({ keycloakOrigin: 'https://external.example' }) }, 'http://localhost:8081'],
]) {
  const load = new Function('fetch', `${oidcLoader}\nreturn readLocalKeycloakOrigin;`)(async (url, options) => {
    if (url !== '/local-oidc.json' || options.redirect !== 'error') throw new Error('unexpected OIDC source');
    return response;
  });
  if (await load() !== expected) throw new Error('incorrect local OIDC origin');
}

const sockets = [];
class FixtureSocket extends EventTarget {
  static CONNECTING = 0;
  static OPEN = 1;
  static CLOSED = 3;
  constructor(url, protocols) {
    super();
    this.protocols = protocols;
    this.sent = [];
    sockets.push(this);
  }
  open(protocol) {
    this.protocol = protocol;
    this.dispatchEvent(new Event('open'));
  }
  send(value) { this.sent.push(JSON.parse(value)); }
  close() { this.dispatchEvent(new Event('close')); }
}

const socketClass = source.slice(
  source.indexOf('class AuthenticatedSocket '), source.indexOf('await finishAuthorizationCallback();'),
);
const AuthenticatedSocket = new Function('WebSocket', `${socketClass}\nreturn AuthenticatedSocket;`)(FixtureSocket);
const offered = ['n2n.room.v2', 'n2n.room.v1'];
const wrapper = new AuthenticatedSocket('ws://localhost/ws', 'fixture', offered);
let opens = 0;
wrapper.addEventListener('open', () => { opens += 1; });
const first = sockets[0];
if (first.protocols?.join() !== offered.join()) throw new Error('room protocols were not offered');
first.dispatchEvent(new Event('error'));
first.close();
const fallback = sockets[1];
if (!fallback || fallback.protocols?.length) throw new Error('legacy handshake was not retried without protocols');
if (first.sent.length) throw new Error('failed handshake sent authentication');
fallback.open('');
const [authentication] = fallback.sent;
if (authentication?.method !== 'session.authenticate' || opens !== 0) throw new Error('socket exposed before authentication');
fallback.dispatchEvent(new MessageEvent('message', { data: JSON.stringify({
  id: authentication.id, result: { actor: {} },
}) }));
if (opens !== 1 || wrapper.protocol !== '') throw new Error('legacy socket was not exposed after authentication');

const upgraded = new AuthenticatedSocket('ws://localhost/ws', 'fixture', offered);
const current = sockets[2];
current.open('n2n.room.v2');
current.dispatchEvent(new MessageEvent('message', { data: JSON.stringify({
  id: current.sent[0].id, result: { actor: {} },
}) }));
if (upgraded.protocol !== 'n2n.room.v2') throw new Error('negotiated v2 was not exposed');

console.log('bootstrap lifecycle invariants passed');
