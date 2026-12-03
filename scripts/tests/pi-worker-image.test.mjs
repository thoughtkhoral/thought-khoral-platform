// SPDX-License-Identifier: Apache-2.0
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('../../', import.meta.url));

test('the Pi profile consumes the reviewed worker image without a platform build', () => {
  const workerImage = `sha256:${'ab'.repeat(32)}`;
  const rendered = execFileSync('podman-compose', ['-f', 'compose.yaml', '-f', 'compose.pi.yaml', 'config'], {
    cwd: root,
    encoding: 'utf8',
    env: {
      ...process.env,
      THOUGHT_KHORAL_PLATFORM_ROOT: root,
      THOUGHT_KHORAL_PI_MEDIATOR_SOURCE: root,
      THOUGHT_KHORAL_PI_WORKER_IMAGE: workerImage,
      THOUGHT_KHORAL_PI_BROKER_IMAGE: 'localhost/pi-test-broker:fixture',
      THOUGHT_KHORAL_PI_UI_IMAGE: 'localhost/pi-test-ui:fixture',
      THOUGHT_KHORAL_PI_ROOM_ADMISSION_JSON: JSON.stringify({
        roomId: '11111111-1111-4111-8111-111111111111',
        humanIds: ['22222222-2222-4222-8222-222222222222'],
      }),
    },
  });
  const service = rendered.match(/^  thought-khoral-pi-agent:\n((?:^    .*\n)+)/m)?.[1];
  assert.ok(service, 'rendered Pi worker service');
  assert.ok(service.includes(`    image: ${workerImage}\n`), 'the provided worker image is selected');
  assert.doesNotMatch(service, /^    build:/m);
});
