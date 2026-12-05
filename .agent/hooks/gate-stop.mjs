#!/usr/bin/env node
// Stop: the agent cannot say "done" while the fast verify tier is red.
// Skips when nothing changed since the last green run. Gives up after 3 blocked stops
// in a row (to avoid an endless loop) and leaves a marker for the next session.
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { spawnSync } from 'node:child_process';
import { readStdinJson, ensureState, STATE, ROOT, tail } from '../lib.mjs';

readStdinJson();
ensureState();

const git = (args) => spawnSync('git', args, { cwd: ROOT, encoding: 'utf8' }).stdout || '';
const changes = git(['status', '--porcelain']);
if (!changes.trim()) process.exit(0);

const fingerprint = crypto.createHash('sha1').update(changes + git(['diff'])).digest('hex');
const greenFile = path.join(STATE, 'last-green');
const attemptsFile = path.join(STATE, 'stop-attempts');
const redFile = path.join(STATE, 'last-verify-failed');

if (fs.existsSync(greenFile) && fs.readFileSync(greenFile, 'utf8') === fingerprint) process.exit(0);

const r = spawnSync('node', [path.join(ROOT, '.agent', 'verify.mjs'), 'fast'], { cwd: ROOT, encoding: 'utf8', timeout: 600000 });

if (r.status === 0) {
  fs.writeFileSync(greenFile, fingerprint);
  fs.rmSync(attemptsFile, { force: true });
  fs.rmSync(redFile, { force: true });
  process.exit(0);
}

const attempts = Number(fs.existsSync(attemptsFile) ? fs.readFileSync(attemptsFile, 'utf8') : 0) + 1;
if (attempts > 3) {
  fs.rmSync(attemptsFile, { force: true });
  fs.writeFileSync(redFile, tail(r.stdout + '\n' + r.stderr, 60));
  process.exit(0); // let it stop; CLAUDE.md tells the agent to report .agent/state/last-verify-failed
}
fs.writeFileSync(attemptsFile, String(attempts));
console.error(`You are not done: verify (fast) is red (attempt ${attempts}/3). ` +
  `Fix the cause, do not weaken or skip checks.\n\n${tail(r.stdout + '\n' + r.stderr, 60)}`);
process.exit(2);
