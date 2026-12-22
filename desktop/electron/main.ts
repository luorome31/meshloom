import { spawn, type ChildProcess } from 'node:child_process';
import { existsSync } from 'node:fs';
import path from 'node:path';
import { app, BrowserWindow, ipcMain, shell } from 'electron';

const API_HOST = '127.0.0.1';
const API_PORT = 8741;
const PREVIEW_PORT = 8742;
const API_BASE = `http://${API_HOST}:${API_PORT}`;
const HEALTH_URL = `${API_BASE}/api/health`;
const SIDECAR_TIMEOUT_MS = 45_000;

let mainWindow: BrowserWindow | null = null;
let sidecar: ChildProcess | null = null;
let isQuitting = false;

const delay = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

function log(message: string): void {
  console.log(`[studio] ${message}`);
}

async function isBackendHealthy(timeoutMs = 900): Promise<boolean> {
  try {
    const res = await fetch(HEALTH_URL, { signal: AbortSignal.timeout(timeoutMs) });
    if (!res.ok) return false;
    const body = (await res.json()) as { ok?: boolean };
    return body.ok !== false;
  } catch {
    return false;
  }
}

function resolveRepoRoot(): string | null {
  const candidates = [
    process.env.STUDIO_ROOT,
    path.resolve(__dirname, '..', '..'), // desktop/dist-electron -> repository root
    process.cwd(),
    path.resolve(process.cwd(), '..'),
    app.isPackaged ? process.resourcesPath : undefined,
  ].filter((value): value is string => Boolean(value));

  for (const candidate of candidates) {
    if (
      existsSync(path.join(candidate, '.venv', 'bin', 'python')) &&
      existsSync(path.join(candidate, 'backend'))
    ) {
      return candidate;
    }
  }
  for (const candidate of candidates) {
    if (existsSync(path.join(candidate, 'backend'))) return candidate;
  }
  return null;
}

function resolvePython(root: string): string {
  const venvPython = path.join(root, '.venv', 'bin', 'python');
  if (existsSync(venvPython)) return venvPython;
  return process.env.STUDIO_PYTHON || 'python3';
}

async function ensureSidecar(): Promise<void> {
  if (await isBackendHealthy()) {
    log('backend already reachable at ' + API_BASE);
    return;
  }

  const root = resolveRepoRoot();
  if (!root) {
    console.warn('[studio] backend/ not found — UI will keep retrying the local API on its own');
    return;
  }

  const python = resolvePython(root);
  log(`spawning sidecar: ${python} -m backend --port ${API_PORT} --preview-port ${PREVIEW_PORT} (cwd=${root})`);

  const child = spawn(
    python,
    ['-m', 'backend', '--port', String(API_PORT), '--preview-port', String(PREVIEW_PORT)],
    {
      cwd: root,
      env: {
        ...process.env,
        PYTHONUNBUFFERED: '1',
      },
      stdio: ['ignore', 'pipe', 'pipe'],
    },
  );
  sidecar = child;

  child.stdout?.on('data', (chunk: Buffer) => {
    process.stdout.write(`[backend] ${chunk.toString()}`);
  });
  child.stderr?.on('data', (chunk: Buffer) => {
    process.stderr.write(`[backend] ${chunk.toString()}`);
  });
  child.on('error', (err) => {
    console.error(`[studio] failed to spawn sidecar: ${err.message}`);
    if (sidecar === child) sidecar = null;
  });
  child.on('exit', (code, signal) => {
    if (sidecar === child) sidecar = null;
    if (!isQuitting) {
      console.warn(`[studio] sidecar exited (code=${code ?? 'null'}, signal=${signal ?? 'null'})`);
    }
  });

  const deadline = Date.now() + SIDECAR_TIMEOUT_MS;
  while (Date.now() < deadline && !isQuitting) {
    if (await isBackendHealthy(700)) {
      log('sidecar is ready');
      return;
    }
    if (child.exitCode !== null) break;
    await delay(350);
  }
  if (!isQuitting) {
    console.warn('[studio] sidecar did not report healthy in time — UI keeps polling /api/health');
  }
}

function stopSidecar(): void {
  const child = sidecar;
  sidecar = null;
  if (!child || child.exitCode !== null) return;
  try {
    child.kill('SIGTERM');
    const killer = setTimeout(() => {
      try {
        if (child.exitCode === null) child.kill('SIGKILL');
      } catch {
        // already gone
      }
    }, 2500);
    killer.unref();
  } catch {
    // ignore
  }
}

function createWindow(): void {
  const win = new BrowserWindow({
    width: 1440,
    height: 900,
    minWidth: 1080,
    minHeight: 680,
    show: false,
    backgroundColor: '#090a0c',
    autoHideMenuBar: true,
    title: '造境台 Studio',
    webPreferences: {
      preload: path.join(__dirname, 'preload.cjs'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      spellcheck: false,
    },
  });

  mainWindow = win;

  win.once('ready-to-show', () => {
    win.show();
  });

  win.on('closed', () => {
    if (mainWindow === win) mainWindow = null;
  });

  win.webContents.setWindowOpenHandler(({ url }) => {
    if (/^https?:\/\//i.test(url)) void shell.openExternal(url);
    return { action: 'deny' };
  });

  const devServerUrl = process.env.VITE_DEV_SERVER_URL;
  if (devServerUrl) {
    log(`loading dev renderer: ${devServerUrl}`);
    void win.loadURL(devServerUrl);
  } else {
    const indexHtml = path.join(__dirname, '..', 'dist', 'index.html');
    log(`loading production renderer: ${indexHtml}`);
    void win.loadFile(indexHtml);
  }
}

const gotSingleInstanceLock = app.requestSingleInstanceLock();
if (!gotSingleInstanceLock) {
  app.quit();
} else {
  app.on('second-instance', () => {
    if (mainWindow) {
      if (mainWindow.isMinimized()) mainWindow.restore();
      mainWindow.focus();
    }
  });

  app.whenReady().then(() => {
    if (process.env.STUDIO_NO_SANDBOX === '1') {
      app.commandLine.appendSwitch('no-sandbox');
    }
    app.setName('造境台 Studio');

    ipcMain.handle('studio:open-external', async (_event, url: unknown) => {
      if (typeof url === 'string' && /^https?:\/\//i.test(url)) {
        await shell.openExternal(url);
      }
    });

    createWindow();
    void ensureSidecar();

    app.on('activate', () => {
      if (BrowserWindow.getAllWindows().length === 0) createWindow();
    });
  });

  app.on('before-quit', () => {
    isQuitting = true;
    stopSidecar();
  });

  app.on('window-all-closed', () => {
    isQuitting = true;
    stopSidecar();
    if (process.platform !== 'darwin') app.quit();
  });
}
