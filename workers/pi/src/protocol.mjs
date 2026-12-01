// SPDX-License-Identifier: Apache-2.0
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import Ajv2020 from 'ajv/dist/2020.js';
import addFormats from 'ajv-formats';

export const MAX_INPUT = 65_536;
export const TASK_ID = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/;
export const MODEL = 'rits/meta-models/Muse-Spark-Open-816B-A42B-NVFP4';
const schema = JSON.parse(readFileSync(new URL('../contracts/profile.schema.json', import.meta.url), 'utf8'));
const ajv = new Ajv2020({ strict: true });
addFormats(ajv);
ajv.addSchema(schema);
const inputShape = ajv.getSchema(schema.$id + '#/$defs/input');
const resultShape = ajv.getSchema(schema.$id + '#/$defs/result');

function canonical(value) {
  if (Array.isArray(value)) return value.map(canonical);
  if (value !== null && typeof value === 'object') {
    return Object.fromEntries(Object.keys(value).sort().map(key => [key, canonical(value[key])]));
  }
  return value;
}

export function validInput(input) {
  if (!inputShape(input) || Buffer.byteLength(JSON.stringify(input)) > MAX_INPUT) return false;
  const { contextDigest, ...preimage } = input;
  const digest = createHash('sha256').update(JSON.stringify(canonical(preimage))).digest('hex');
  if (digest !== contextDigest) return false;
  const events = new Set();
  let sequence = 0;
  for (const entry of input.entries) {
    if (events.has(entry.eventId) || entry.sequence <= sequence) return false;
    events.add(entry.eventId);
    sequence = entry.sequence;
  }
  const last = input.entries.at(-1);
  return last.sequence === input.revision && last.eventId === input.triggerEventId &&
    last.authorId === input.requesterId && last.authorRole === 'human';
}

export function binding({ profileVersion, taskId, roomId, agentId, contextDigest }) {
  return { profileVersion, taskId, roomId, agentId, contextDigest };
}

export function terminal(binding, outcome) {
  const candidate = outcome?.status === 'completed'
    ? { status: 'completed', text: outcome.text }
    : { status: 'failed', code: outcome?.code };
  const result = { ...binding, ...candidate };
  if (resultShape(result)) return result;
  return { ...binding, status: 'failed', code: 'invalid_response' };
}
