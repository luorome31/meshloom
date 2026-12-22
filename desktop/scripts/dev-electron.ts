import { spawn } from 'node:child_process';
import { createRequire } from 'node:module';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { buildElectron } from './build-electron.ts';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const require = createRequire(import.meta.url);
const electronPath = require('electron') as unknown as string;
const DEV_URL = process.env.VITE_DEV_SERVER_URL ?? 'http://127.0.0.1:5173';

const delay = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

async function waitForDevServer(url: string, timeoutMs = 60_000): Promise<boolean> {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    try {
      const res = await fetch(url, { signal: AbortSignal.timeout(1200) });
      if (res.ok) return true;
    } catch {
      // keep polling
    }
    await delay(300);
  }
  return false;
}

async function main(): Promise<void> {
  await buildElectron();

  const ready = await waitForDevServer(DEV_URL);
  if (!ready) {
    console.error(`[dev-electron] Vite dev server did not respond at ${DEV_URL}`);
    process.exitCode = 1;
    return;
  }

  const args = ['.'];
  if (process.env.STUDIO_NO_SANDBOX === '1') args.push('--no-sandbox');

  const child = spawn(electronPath, args, {
    cwd: root,
    stdio: 'inherit',
    env: {
      ...process.env,
      VITE_DEV_SERVER_URL: DEV_URL,
    },
  });

  const shutdown = () => {
    if (child.exitCode === null) child.kill('SIGTERM');
  };
  process.on('SIGINT', shutdown);
  process.on('SIGTERM', shutdown);

  child.on('exit', (code) => {
    process.exit(code ?? 0);
  });
}

main().catch((err) => {
  console.error('[dev-electron] failed:', err);
  process.exit(1);
});
