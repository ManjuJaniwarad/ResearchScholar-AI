/**
 * Cross-platform pytest runner for backend/app/tests.
 */

import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';

const isWin = process.platform === 'win32';
const rootDir = process.cwd();
const venvPython = path.join(rootDir, '.venv', isWin ? 'Scripts' : 'bin', isWin ? 'python.exe' : 'python');
const pythonCmd = fs.existsSync(venvPython) ? venvPython : isWin ? 'python' : 'python3';

const extraArgs = process.argv.slice(2);
const result = spawnSync(
  pythonCmd,
  ['-m', 'pytest', 'backend/app/tests', '-v', ...extraArgs],
  {
    cwd: rootDir,
    stdio: 'inherit',
    env: { ...process.env, PYTHONPATH: rootDir }
  }
);

process.exit(result.status ?? 1);
