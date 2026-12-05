#!/usr/bin/env node
// PreToolUse (Edit|Write|MultiEdit|NotebookEdit): blocks edits that must never happen.
// Exit 2 = action blocked, stderr is shown to the agent.
import fs from 'node:fs';
import path from 'node:path';
import { config, readStdinJson, rel, matchesAny, STATE } from '../lib.mjs';

const input = readStdinJson();
const file = input.tool_input?.file_path || input.tool_input?.notebook_path;
if (!file) process.exit(0);

const cfg = config();
const f = rel(file);

for (const rule of cfg.protected || []) {
  if (matchesAny(f, rule.globs)) {
    console.error(`BLOCKED: ${f} is protected. Reason: ${rule.why}. ` +
      `If this change is really needed, stop and ask the user.`);
    process.exit(2);
  }
}

if (fs.existsSync(path.join(STATE, 'tests-locked')) && matchesAny(f, cfg.testGlobs)) {
  console.error(`BLOCKED: tests are locked during a fix task (${f}). ` +
    `Fix the code, not the test. If the test itself is wrong, stop and ask the user.`);
  process.exit(2);
}

process.exit(0);
