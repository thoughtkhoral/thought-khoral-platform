import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

test('gateway token issuance leaves room for a second boundary under the broker limit', () => {
  const realm = JSON.parse(readFileSync(new URL('../../keycloak/thought-khoral-dev-realm.json', import.meta.url)));
  const gateway = realm.clients.find(({ clientId }) => clientId === 'thought-khoral-agent-gateway');
  const lifetime = Number(gateway.attributes['access.token.lifespan']);
  assert.ok(Number.isInteger(lifetime) && lifetime > 0 && lifetime + 1 <= 300);
});
