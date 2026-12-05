#!/usr/bin/env node
// One entry point for "is it correct?". Usage: node .agent/verify.mjs [fast|full]
// fast = config.verify.fast + every script in .agent/checks/
// full = fast + config.verify.full
import fs from 'node:fs';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { config, AGENT, ROOT, tail } from './lib.mjs';

const tier = process.argv[2] === 'full' ? 'full' : 'fast';
const cfg = config();

const steps = [...(cfg.verify?.fast || [])];
const checksDir = path.join(AGENT, 'checks');
if (fs.existsSync(checksDir)) {
  for (const f of fs.readdirSync(checksDir).filter((n) => n.endsWith('.mjs')).sort()) {
    steps.push({ name: `check:${f.replace(/\.mjs$/, '')}`, cmd: `node ${JSON.stringify(path.join('.agent', 'checks', f))}` });
  }
}
if (tier === 'full') steps.push(...(cfg.verify?.full || []));

let failed = 0;
for (const s of steps) {
  const t = Date.now();
  const r = spawnSync(s.cmd, { cwd: ROOT, shell: true, encoding: 'utf8', timeout: (s.timeoutSec || 300) * 1000 });
  const ok = r.status === 0;
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${s.name}  (${((Date.now() - t) / 1000).toFixed(1)}s)`);
  if (!ok) { failed++; console.log(tail(r.stdout + '\n' + r.stderr, 40).replace(/^/gm, '    ')); }
}
console.log(failed ? `\nverify ${tier}: ${failed} step(s) failed` : `\nverify ${tier}: all ${steps.length} steps green`);
process.exit(failed ? 1 : 0);
