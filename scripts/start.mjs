/**
 * Cross-platform production server runner (MongoDB preflight check + FastAPI serving API & dist/ SPA).
 */

import 'dotenv/config';
import { spawn, spawnSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';

const isWin = process.platform === 'win32';
const rootDir = process.cwd();
const venvPython = path.join(rootDir, '.venv', isWin ? 'Scripts' : 'bin', isWin ? 'python.exe' : 'python');
const pythonCmd = fs.existsSync(venvPython) ? venvPython : isWin ? 'python' : 'python3';
const port = String(process.env.PORT || 3000);

const mongoCheck = spawnSync(
  pythonCmd,
  [
    '-c',
    [
      'from backend.app.core.database import get_mongo_manager;',
      'info = get_mongo_manager().ping();',
      'print(f"[ResearchScholar AI] MongoDB status={info[\'status\']} db={info[\'database\']} uri={info[\'uri\']}");',
      'raise SystemExit(0 if info.get("connected") else 2)',
    ].join(' ')
  ],
  {
    cwd: rootDir,
    stdio: 'inherit',
    env: { ...process.env, PYTHONPATH: rootDir }
  }
);
if (mongoCheck.status !== 0) {
  console.warn(
    '[ResearchScholar AI] Warning: MongoDB server did not respond during startup preflight. ' +
      (isWin ? 'Start Windows service: net start MongoDB' : 'Ensure mongod is running.')
  );
}

const server = spawn(
  pythonCmd,
  ['-m', 'uvicorn', 'backend.app.main:app', '--host', '0.0.0.0', '--port', port],
  {
    cwd: rootDir,
    stdio: 'inherit',
    env: { ...process.env, PYTHONPATH: rootDir, PYTHONUNBUFFERED: '1' }
  }
);

server.on('exit', (code) => process.exit(code ?? 0));
process.on('SIGINT', () => server.kill('SIGTERM'));
process.on('SIGTERM', () => server.kill('SIGTERM'));
