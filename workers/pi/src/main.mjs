// SPDX-License-Identifier: Apache-2.0
import { mkdir, readFile } from 'node:fs/promises';
import { startWorker } from './server.mjs';

process.umask(0o077);
const { THOUGHT_KHORAL_PI_WORKER_SECRET_FILE: secretFile, THOUGHT_KHORAL_PI_WORKER_STATE_DIR: stateDirectory } = process.env;
const token = (await readFile(secretFile, 'utf8')).trimEnd();
await mkdir(stateDirectory, { mode: 0o700, recursive: true });
const worker = await startWorker({
  stateDirectory, token, proxy: new URL('http://127.0.0.1:3128/v1/'),
});
async function stop() {
  await worker.close();
}
process.once('SIGTERM', stop);
process.once('SIGINT', stop);
