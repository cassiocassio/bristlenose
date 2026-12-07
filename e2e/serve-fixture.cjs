// Run the E2E server against a disposable copy, including its range-test media.
const { cpSync, mkdtempSync, rmSync, writeFileSync } = require('node:fs');
const { tmpdir } = require('node:os');
const { join, resolve } = require('node:path');
const { spawn } = require('node:child_process');

const root = resolve(__dirname, '..');
const fixture = join(root, 'tests/fixtures/smoke-test/input');
const temporary = mkdtempSync(join(tmpdir(), 'bristlenose-e2e-'));
const project = join(temporary, 'project');
cpSync(fixture, project, {
  recursive: true,
  // Never copy a live SQLite database or its journal from another test run.
  filter: (path) => !/[\\/]bristlenose\.db(?:-wal|-shm)?$/.test(path),
});
// This is intentionally not a decodable recording: the test checks a range fetch.
writeFileSync(join(project, 'gate-range.mp4'), Buffer.alloc(4096));
const executable = process.env.CI ? 'bristlenose' : join(root, '.venv/bin/bristlenose');
const child = spawn(executable, ['serve', project, '--port', process.argv[2], '--no-open'], {
  stdio: 'inherit',
});
let stopping = false;
for (const signal of ['SIGINT', 'SIGTERM']) {
  process.on(signal, () => {
    stopping = true;
    child.kill(signal);
  });
}
child.on('error', (error) => {
  console.error(error);
  rmSync(temporary, { recursive: true, force: true });
  process.exitCode = 1;
});
child.on('exit', (code) => {
  rmSync(temporary, { recursive: true, force: true });
  process.exitCode = stopping ? 0 : (code ?? 1);
});
