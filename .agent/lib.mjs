// Shared helpers for the agent harness. No dependencies: Node 18+ only.
import fs from 'node:fs';
import path from 'node:path';

export const ROOT = process.env.CLAUDE_PROJECT_DIR || process.cwd();
export const AGENT = path.join(ROOT, '.agent');
export const STATE = path.join(AGENT, 'state');

export function readJson(file, fallback = null) {
  try { return JSON.parse(fs.readFileSync(file, 'utf8')); } catch { return fallback; }
}

export function config() {
  return readJson(path.join(AGENT, 'config.json'), {});
}

export function readStdinJson() {
  try { return JSON.parse(fs.readFileSync(0, 'utf8') || '{}'); } catch { return {}; }
}

// Path of a file relative to the project root, always with forward slashes.
export function rel(file) {
  return path.relative(ROOT, path.resolve(ROOT, file)).split(path.sep).join('/');
}

// Minimal glob: ** = any number of folders, * = anything except "/", ? = one char.
export function globToRegExp(glob) {
  let re = '';
  for (let i = 0; i < glob.length; i++) {
    const c = glob[i];
    if (c === '*' && glob[i + 1] === '*') {
      if (glob[i + 2] === '/') { re += '(?:.*/)?'; i += 2; } else { re += '.*'; i += 1; }
    } else if (c === '*') re += '[^/]*';
    else if (c === '?') re += '[^/]';
    else re += c.replace(/[.+^${}()|[\]\\]/g, '\\$&');
  }
  return new RegExp('^' + re + '$');
}

export function matchesAny(file, globs = []) {
  return globs.some((g) => globToRegExp(g).test(file));
}

export function ensureState() {
  fs.mkdirSync(STATE, { recursive: true });
}

export function tail(text, lines = 40) {
  return String(text || '').trim().split('\n').slice(-lines).join('\n');
}
