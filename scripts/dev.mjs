/**
 * Unified Cross-Platform Development Server Runner (Vite on port 3000 + FastAPI on port 8001).
 * Works cleanly on Linux, macOS, and Windows.
 * Ensures Python .venv with PyMongo and FastAPI dependencies is ready, checks MongoDB reachability,
 * and starts FastAPI + Vite dev servers.
 */

import 'dotenv/config';
import { spawn, spawnSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';

const isWin = process.platform === 'win32';
const rootDir = process.cwd();
const venvDir = path.join(rootDir, '.venv');
const venvBinDir = path.join(venvDir, isWin ? 'Scripts' : 'bin');
const venvBin = (name) => path.join(venvBinDir, isWin ? `${name}.exe` : name);

const venvPython = venvBin('python');
const venvPip = venvBin('pip');
const venvUvicorn = venvBin('uvicorn');

const frontendPort = String(process.env.PORT || 3000);
// Avoid port 8000 because the container control-plane agent binds *:8000
const backendPort = String(process.env.FASTAPI_PORT || 8001);

function findSystemPython() {
  const candidates = isWin
    ? [
        ['py', ['-3']],
        ['python', []],
        ['python3', []]
      ]
    : [
        ['python3', []],
        ['python', []]
      ];
  for (const [cmd, args] of candidates) {
    const probe = spawnSync(cmd, [...args, '--version'], { cwd: rootDir, stdio: 'ignore' });
    if (probe.status === 0) {
      return { cmd, args };
    }
  }
  return null;
}

function hasPyMongoInstalled() {
  if (!fs.existsSync(venvPython)) return false;
  const probe = spawnSync(venvPython, ['-c', 'import pymongo'], { cwd: rootDir, stdio: 'ignore' });
  return probe.status === 0;
}

async function ensurePythonVenv() {
  if (fs.existsSync(venvPython) && fs.existsSync(venvUvicorn) && hasPyMongoInstalled()) {
    return;
  }

  console.log('[ResearchScholar AI] Bootstrapping Python .venv for FastAPI + MongoDB backend...');
  if (!fs.existsSync(venvPython)) {
    const sysPy = findSystemPython();
    if (!sysPy) {
      console.error('[ResearchScholar AI] Python 3.10+ not found on PATH. Install Python 3.10+ and retry.');
      process.exit(1);
    }
    let mkVenv = spawnSync(sysPy.cmd, [...sysPy.args, '-m', 'venv', venvDir], {
      cwd: rootDir,
      stdio: 'inherit'
    });
    if (mkVenv.status !== 0) {
      mkVenv = spawnSync(sysPy.cmd, [...sysPy.args, '-m', 'venv', '--without-pip', venvDir], {
        cwd: rootDir,
        stdio: 'inherit'
      });
    }
    if (mkVenv.status !== 0 || !fs.existsSync(venvPython)) {
      console.error('[ResearchScholar AI] Failed to create Python .venv.');
      process.exit(mkVenv.status || 1);
    }
  }

  if (!fs.existsSync(venvPip)) {
    const ensurePip = spawnSync(venvPython, ['-m', 'ensurepip', '--upgrade'], {
      cwd: rootDir,
      stdio: 'inherit'
    });
    if (ensurePip.status !== 0 || !fs.existsSync(venvPip)) {
      try {
        const res = await fetch('https://bootstrap.pypa.io/get-pip.py');
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const script = await res.text();
        const getPip = spawnSync(venvPython, ['-'], {
          cwd: rootDir,
          input: script,
          stdio: ['pipe', 'inherit', 'inherit']
        });
        if (getPip.status !== 0) {
          throw new Error(`get-pip exited with ${getPip.status}`);
        }
      } catch (err) {
        console.error(`[ResearchScholar AI] Failed to bootstrap pip in .venv: ${err.message}`);
        process.exit(1);
      }
    }
  }

  const reqFile = path.join(rootDir, 'backend', 'requirements.txt');
  const pipInstall = spawnSync(venvPython, ['-m', 'pip', 'install', '-r', reqFile], {
    cwd: rootDir,
    stdio: 'inherit'
  });
  if (pipInstall.status !== 0) {
    console.error('[ResearchScholar AI] Failed to install backend/requirements.txt.');
    process.exit(pipInstall.status || 1);
  }
}

await ensurePythonVenv();

// 1. Non-blocking MongoDB connectivity + schema/index pre-flight check
const mongoCheck = spawnSync(
  venvPython,
  [
    '-c',
    [
      'from backend.app.core.database import get_mongo_manager;',
      'mgr = get_mongo_manager();',
      'info = mgr.ping();',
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
    '[ResearchScholar AI] MongoDB Community Server is not reachable right now. ' +
      'FastAPI will stay up in degraded mode and retry per request. ' +
      (isWin
        ? 'Start Windows service: net start MongoDB'
        : 'Start local mongod before running database operations.')
  );
}

// 2. Start FastAPI backend on 127.0.0.1:8001
const backendProc = spawn(
  venvPython,
  ['-m', 'uvicorn', 'backend.app.main:app', '--host', '127.0.0.1', '--port', backendPort],
  {
    cwd: rootDir,
    stdio: 'inherit',
    env: {
      ...process.env,
      PYTHONPATH: rootDir,
      PYTHONUNBUFFERED: '1'
    }
  }
);

// 3. Start Vite dev server on 0.0.0.0:3000 via Node entry (Windows + POSIX compatible)
const viteEntry = path.join(rootDir, 'node_modules', 'vite', 'bin', 'vite.js');
const viteProc = spawn(
  fs.existsSync(viteEntry) ? process.execPath : isWin ? 'npx.cmd' : 'npx',
  fs.existsSync(viteEntry)
    ? [viteEntry, '--host', '0.0.0.0', '--port', frontendPort]
    : ['vite', '--host', '0.0.0.0', '--port', frontendPort],
  {
    cwd: rootDir,
    stdio: 'inherit',
    env: {
      ...process.env,
      PORT: frontendPort,
      VITE_API_PROXY_TARGET: `http://127.0.0.1:${backendPort}`
    }
  }
);

let shuttingDown = false;
function shutdown(code = 0) {
  if (shuttingDown) return;
  shuttingDown = true;
  if (viteProc && !viteProc.killed) viteProc.kill('SIGTERM');
  if (backendProc && !backendProc.killed) backendProc.kill('SIGTERM');
  setTimeout(() => process.exit(code), 300);
}

process.on('SIGINT', () => shutdown(0));
process.on('SIGTERM', () => shutdown(0));

backendProc.on('exit', (code) => {
  if (!shuttingDown) {
    console.error(`[ResearchScholar AI] FastAPI exited with code ${code}`);
    shutdown(code || 1);
  }
});

viteProc.on('exit', (code) => {
  if (!shuttingDown) {
    console.error(`[ResearchScholar AI] Vite exited with code ${code}`);
    shutdown(code || 1);
  }
});
