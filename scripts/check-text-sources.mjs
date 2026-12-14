import {execFileSync} from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {TextDecoder} from 'node:util';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const extensions = new Set([
  '.py', '.js', '.jsx', '.mjs', '.cjs', '.ts', '.tsx', '.css', '.scss',
  '.json', '.md', '.ps1', '.ini', '.toml', '.html', '.yml', '.yaml', '.sql', '.sh', '.txt',
]);
const paths = execFileSync('git', ['ls-files', '-z'], {cwd: root})
  .toString('utf8').split('\0').filter(Boolean)
  .filter((file) => extensions.has(path.extname(file).toLowerCase()));
const issues = [];
const utf8 = new TextDecoder('utf-8', {fatal: true});

function inspect(label, name, bytes) {
  if (bytes.includes(0)) issues.push(`${label}:${name}: contains ${bytes.filter((byte) => byte === 0).length} NUL byte(s)`);
  if (bytes.length >= 2 && ((bytes[0] === 0xff && bytes[1] === 0xfe) || (bytes[0] === 0xfe && bytes[1] === 0xff))) {
    issues.push(`${label}:${name}: contains a UTF-16 BOM`);
  }
  if (bytes.length >= 3 && bytes[0] === 0xef && bytes[1] === 0xbb && bytes[2] === 0xbf) {
    issues.push(`${label}:${name}: contains a UTF-8 BOM`);
  }
  try { utf8.decode(bytes); }
  catch { issues.push(`${label}:${name}: is not valid UTF-8`); }
}

for (const file of paths) {
  const absolute = path.join(root, file);
  if (fs.existsSync(absolute)) inspect('worktree', file, fs.readFileSync(absolute));

  for (const ref of ['HEAD', ':']) {
    try {
      const object = ref === ':' ? `:${file}` : `${ref}:${file}`;
      inspect(ref === ':' ? 'index' : ref, file, execFileSync('git', ['show', object], {
        cwd: root, maxBuffer: 128 * 1024 * 1024, stdio: ['ignore', 'pipe', 'ignore'],
      }));
    } catch (error) {
      // New files have no HEAD object; deleted files may have no worktree copy.
      if (ref === 'HEAD' && error.status === 128) continue;
      if (ref === ':' && error.status === 128) continue;
      throw error;
    }
  }
}

if (issues.length) {
  console.error(`Text source integrity failed (${issues.length} issue(s)):\n- ${issues.join('\n- ')}`);
  process.exit(1);
}
console.log(`Text source integrity passed: ${paths.length} tracked text files checked in HEAD, index and worktree.`);
