// SPDX-License-Identifier: Apache-2.0
import { once } from 'node:events';
import { appendFileSync, readFileSync, writeFileSync } from 'node:fs';
import { createServer } from 'node:http';

import { MODEL } from '../src/protocol.mjs';
import { startWorker } from '../src/server.mjs';

const { stateDirectory, workerSecret, capture, ready } = JSON.parse(readFileSync(process.argv[2], 'utf8'));
let count = 0;
const provider = createServer(async (request, response) => {
  let raw = '';
  for await (const chunk of request) raw += chunk;
  const payload = JSON.parse(raw);
  const transcript = JSON.parse(payload.messages.at(-1).content);
  const text = transcript.entries.map(entry => entry.text);
  const record = {
    number: ++count,
    path: request.url,
    expectedModel: payload.model === MODEL,
    unauthenticatedLocalProxy: !request.headers.authorization,
    noTools: !payload.tools?.length,
    publicSeed: text.includes('public fixture seed'),
    privateSeed: text.includes('targeted fixture canary'),
    crossRoomSeed: text.includes('other room fixture canary'),
    sawPriorPiReply: text.includes('Pi fixture reply 1'),
    trigger: text.at(-1),
  };
  appendFileSync(capture, JSON.stringify(record) + '\n', { mode: 0o600 });
  response.writeHead(200, { 'content-type': 'text/event-stream' });
  const chunk = (delta, finish_reason = null) => 'data: ' + JSON.stringify({
    id: 'fixture-' + count, object: 'chat.completion.chunk', created: 1, model: MODEL,
    choices: [{ index: 0, delta, finish_reason }],
  }) + '\n\n';
  response.end(chunk({ role: 'assistant', content: 'Pi fixture reply ' + count }) +
    chunk({}, 'stop') + 'data: [DONE]\n\n');
});
provider.listen(0, '127.0.0.1');
await once(provider, 'listening');
const worker = await startWorker({
  stateDirectory, token: workerSecret, proxy: new URL('http://127.0.0.1:' + provider.address().port + '/v1/'),
  host: '127.0.0.1', port: 0,
});
writeFileSync(ready, String(worker.port), { mode: 0o600 });

process.once('SIGTERM', async () => {
  await worker.close();
  provider.closeAllConnections();
  provider.close();
});
