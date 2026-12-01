// SPDX-License-Identifier: Apache-2.0
import { constants, closeSync, fstatSync, lstatSync, openSync } from 'node:fs';
import { join } from 'node:path';
import { DatabaseSync } from 'node:sqlite';
import { terminal } from './protocol.mjs';

export function openReceipts(directory) {
  const stat = lstatSync(directory);
  if (!stat.isDirectory() || (stat.mode & 0o077) || stat.uid !== process.getuid()) {
    throw new Error('Expected an owner-only Pi worker state directory');
  }
  const path = join(directory, 'receipts.sqlite3');
  const descriptor = openSync(path, constants.O_CREAT | constants.O_RDWR | constants.O_NOFOLLOW, 0o600);
  try {
    const stat = fstatSync(descriptor);
    if (!stat.isFile() || stat.uid !== process.getuid() || (stat.mode & 0o077)) {
      throw new Error('Expected an owner-only Pi worker receipt database');
    }
  } finally {
    closeSync(descriptor);
  }

  const db = new DatabaseSync(path);
  try {
    db.exec(`
      PRAGMA busy_timeout = 0;
      PRAGMA locking_mode = EXCLUSIVE;
      PRAGMA synchronous = FULL;
      BEGIN EXCLUSIVE;
      CREATE TABLE IF NOT EXISTS receipts (
        task_id TEXT PRIMARY KEY,
        binding TEXT NOT NULL,
        result TEXT
      ) STRICT;
    `);
    const running = db.prepare('SELECT task_id, binding FROM receipts WHERE result IS NULL');
    const complete = db.prepare('UPDATE receipts SET result = ? WHERE task_id = ? AND result IS NULL');
    for (const row of running.all()) {
      const result = terminal(JSON.parse(row.binding), { status: 'failed', code: 'interrupted' });
      complete.run(JSON.stringify(result), row.task_id);
    }
    db.exec('COMMIT');
    const lookup = db.prepare('SELECT binding, result FROM receipts WHERE task_id = ?');
    const reserve = db.prepare('INSERT INTO receipts(task_id, binding) VALUES (?, ?)');
    return {
      get: task => lookup.get(task),
      reserve: value => reserve.run(value.taskId, JSON.stringify(value)),
      complete: (task, result) => complete.run(JSON.stringify(result), task),
      close: () => db.close(),
    };
  } catch (error) {
    db.close();
    throw error;
  }
}
