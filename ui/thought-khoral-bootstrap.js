import { readConversationAdmission } from './codex-admission.js';
const clientId = 'thought-khoral-workspace';
const keycloakOrigin = await readLocalKeycloakOrigin();
const realm = 'thought-khoral';
const authorizationEndpoint = `${keycloakOrigin}/realms/${realm}/protocol/openid-connect/auth`;
const tokenEndpoint = `${keycloakOrigin}/realms/${realm}/protocol/openid-connect/token`;
const sessionKey = 'thought-khoral.oidc.tokens';
const transactionKey = 'thought-khoral.oidc.transaction';

async function readLocalKeycloakOrigin() {
  try {
    const response = await fetch('/local-oidc.json', { cache: 'no-store', redirect: 'error' });
    if (response.ok) {
      const { keycloakOrigin } = await response.json();
      const origin = new URL(keycloakOrigin);
      if (origin.protocol === 'http:' && origin.hostname === 'localhost' &&
          origin.port && origin.origin === keycloakOrigin) return keycloakOrigin;
    }
  } catch {}
  return 'http://localhost:8081';
}

function encodeBase64Url(bytes) {
  return btoa(String.fromCharCode(...bytes))
    .replaceAll('+', '-')
    .replaceAll('/', '_')
    .replaceAll('=', '');
}

function randomValue() {
  return encodeBase64Url(crypto.getRandomValues(new Uint8Array(32)));
}

function readJwtPayload(token) {
  try {
    const payload = token.split('.')[1].replaceAll('-', '+').replaceAll('_', '/');
    return JSON.parse(atob(payload));
  } catch {
    return {};
  }
}

function readTokens() {
  try {
    return JSON.parse(sessionStorage.getItem(sessionKey) ?? 'null');
  } catch {
    return null;
  }
}

function storeTokens(response) {
  const claims = readJwtPayload(response.access_token);
  const tokens = {
    accessToken: response.access_token,
    refreshToken: response.refresh_token,
    expiresAt: Number(claims.exp ?? 0),
    role: claims.n2n_role === 'agent' ? 'agent' : 'human',
  };
  sessionStorage.setItem(sessionKey, JSON.stringify(tokens));
  return tokens;
}

async function tokenRequest(parameters) {
  const response = await fetch(tokenEndpoint, {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body: new URLSearchParams({ client_id: clientId, ...parameters }),
  });
  if (!response.ok) {
    throw new Error(`OIDC token request failed (${response.status})`);
  }
  return storeTokens(await response.json());
}

async function finishAuthorizationCallback() {
  const url = new URL(location.href);
  const code = url.searchParams.get('code');
  if (!code) return;

  const transaction = JSON.parse(sessionStorage.getItem(transactionKey) ?? 'null');
  if (!transaction || url.searchParams.get('state') !== transaction.state) {
    throw new Error('OIDC callback state did not match');
  }
  await tokenRequest({
    grant_type: 'authorization_code',
    code,
    code_verifier: transaction.verifier,
    redirect_uri: transaction.redirectUri,
  });
  sessionStorage.removeItem(transactionKey);
  url.searchParams.delete('code');
  url.searchParams.delete('iss');
  url.searchParams.delete('session_state');
  url.searchParams.delete('state');
  history.replaceState({}, '', url);
}

async function beginAuthorization() {
  const verifier = randomValue();
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(verifier));
  const state = randomValue();
  const redirectUri = `${location.origin}${location.pathname}${location.search}`;
  sessionStorage.setItem(transactionKey, JSON.stringify({ redirectUri, state, verifier }));
  const url = new URL(authorizationEndpoint);
  url.search = new URLSearchParams({
    client_id: clientId,
    code_challenge: encodeBase64Url(new Uint8Array(digest)),
    code_challenge_method: 'S256',
    redirect_uri: redirectUri,
    response_type: 'code',
    scope: 'openid profile',
    state,
  });
  location.assign(url);
  return new Promise(() => {});
}

async function getAccessToken() {
  const tokens = readTokens();
  if (!tokens) return beginAuthorization();
  if (tokens.expiresAt > Date.now() / 1000 + 30) return tokens.accessToken;
  if (!tokens.refreshToken) return beginAuthorization();
  try {
    const refreshed = await tokenRequest({
      grant_type: 'refresh_token',
      refresh_token: tokens.refreshToken,
    });
    return refreshed.accessToken;
  } catch {
    sessionStorage.removeItem(sessionKey);
    return beginAuthorization();
  }
}

async function piRoomTurnsEnabled() {
  try {
    const response = await fetch('/pi-room-turns.json', { cache: 'no-store', redirect: 'error' });
    return response.ok && (await response.json()).profileVersion === 'thought-khoral.room-text-turn.v1';
  } catch {
    return false;
  }
}

class AuthenticatedSocket extends EventTarget {
  constructor(url, accessToken, protocols = []) {
    super();
    this.readyState = WebSocket.CONNECTING;
    this.connect(url, accessToken, protocols);
  }

  get protocol() {
    return this.socket.protocol;
  }

  connect(url, accessToken, protocols) {
    const socket = new WebSocket(url, protocols);
    this.socket = socket;
    const requestId = crypto.randomUUID();
    let upgraded = false;
    socket.addEventListener('open', () => {
      upgraded = true;
      socket.send(JSON.stringify({
        jsonrpc: '2.0',
        id: requestId,
        method: 'session.authenticate',
        params: { accessToken },
      }));
    });
    socket.addEventListener('message', (event) => {
      if (this.readyState === WebSocket.CONNECTING) {
        try {
          const response = JSON.parse(event.data);
          if (response.id === requestId && response.result?.actor) {
            this.readyState = WebSocket.OPEN;
            this.dispatchEvent(new Event('open'));
            return;
          }
        } catch {}
        this.dispatchEvent(new Event('error'));
        socket.close();
        return;
      }
      this.dispatchEvent(new MessageEvent('message', { data: event.data }));
    });
    socket.addEventListener('error', () => {
      if (upgraded || !protocols.length) this.dispatchEvent(new Event('error'));
    });
    socket.addEventListener('close', () => {
      // Browsers reject an upgrade that omits a requested subprotocol. Older
      // gateways accept an unversioned socket and still use v1 frames.
      if (!upgraded && !this.closing && protocols.length) {
        this.connect(url, accessToken, []);
        return;
      }
      this.readyState = WebSocket.CLOSED;
      this.dispatchEvent(new Event('close'));
    });
  }

  send(data) {
    if (this.readyState !== WebSocket.OPEN) throw new DOMException('Socket is not open');
    this.socket.send(data);
  }

  close() {
    this.closing = true;
    this.socket.close();
  }
}

await finishAuthorizationCallback();
const tokens = readTokens();
const pageUrl = new URL(location.href);
window.thoughtKhoralWorkspace = {
  conversationAdmission: await readConversationAdmission(),
  piRoomTurns: await piRoomTurnsEnabled(),
  roomId: pageUrl.searchParams.get('room') ?? undefined,
  participantRole: tokens?.role ?? 'human',
  getAccessToken,
  createSocket: (url, accessToken, protocols) => new AuthenticatedSocket(url, accessToken, protocols),
  onEnterRoom(roomId) {
    const nextUrl = new URL(location.href);
    nextUrl.searchParams.set('room', roomId);
    history.replaceState({}, '', nextUrl);
  },
  onLeaveRoom() {
    const nextUrl = new URL(location.href);
    nextUrl.searchParams.delete('room');
    history.replaceState({}, '', nextUrl);
  },
};

const appModule = document.querySelector('meta[name="thought-khoral-app-module"]')?.content;
if (!appModule) throw new Error('ThoughtKhoral application module is unavailable');
await import(appModule);
