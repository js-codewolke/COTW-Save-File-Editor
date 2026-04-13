import express from 'express';
import fs from 'node:fs/promises';
import path from 'node:path';
import os from 'node:os';
import { exec, execFile } from 'node:child_process';
import { promisify } from 'node:util';

const execAsync = promisify(exec);
const execFileAsync = promisify(execFile);

const app = express();
const port = Number(process.env.PORT ?? 3210);
const distDir = path.resolve(__dirname);
const projectRoot = path.resolve(distDir, '..');
const toolsRoot = path.resolve(projectRoot, '..');
const pythonBackend = path.resolve(toolsRoot, 'gui_backend.py');

app.use(express.json({ limit: '50mb' }));
app.use(express.static(distDir));

interface PythonResult<T> {
  ok: boolean;
  data: T;
}

async function runPythonBackend<T>(args: string[]): Promise<PythonResult<T>> {
  const attempts: Array<{ command: string; args: string[] }> = process.platform === 'win32'
    ? [
        { command: 'py', args: ['-3', pythonBackend, ...args] },
        { command: 'py', args: [pythonBackend, ...args] },
        { command: 'python', args: [pythonBackend, ...args] },
      ]
    : [{ command: 'python3', args: [pythonBackend, ...args] }, { command: 'python', args: [pythonBackend, ...args] }];

  let lastError: unknown;
  for (const attempt of attempts) {
    try {
      const { stdout } = await execFileAsync(attempt.command, attempt.args, {
        cwd: toolsRoot,
        maxBuffer: 50 * 1024 * 1024,
      });
      const text = stdout.trim();
      const data = text ? (JSON.parse(text) as T) : ({} as T);
      return { ok: true, data };
    } catch (error: any) {
      lastError = error;
      const stdout = error?.stdout?.trim();
      if (stdout) {
        try {
          const parsed = JSON.parse(stdout) as T & { error?: string };
          return { ok: false, data: parsed };
        } catch {
          // continue to next attempt
        }
      }
    }
  }

  throw lastError;
}

async function writeTempPayload(payload: unknown): Promise<string> {
  const tempDir = await fs.mkdtemp(path.join(os.tmpdir(), 'cotw-editor-'));
  const tempFile = path.join(tempDir, 'payload.json');
  await fs.writeFile(tempFile, JSON.stringify(payload, null, 2), 'utf-8');
  return tempFile;
}

async function cleanupTempPayload(tempFile: string): Promise<void> {
  try {
    await fs.rm(path.dirname(tempFile), { recursive: true, force: true });
  } catch {
    // ignore cleanup errors
  }
}

async function openBrowser(url: string): Promise<void> {
  try {
    if (process.env.COTW_EDITOR_NO_BROWSER === '1') {
      return;
    }
    if (process.platform === 'win32') {
      await execAsync(`start "" "${url}"`, { shell: 'cmd.exe' });
      return;
    }
    if (process.platform === 'darwin') {
      await execFileAsync('open', [url]);
      return;
    }
    await execFileAsync('xdg-open', [url]);
  } catch {
    // ignore browser launch issues
  }
}

app.get('/api/health', (_req, res) => {
  res.json({ ok: true });
});

app.get('/api/discover', async (_req, res) => {
  try {
    const result = await runPythonBackend<Record<string, unknown>>(['discover']);
    if (!result.ok) {
      res.status(400).json(result.data);
      return;
    }
    res.json(result.data);
  } catch (error: any) {
    res.status(500).json({ error: error?.message ?? 'Unbekannter Fehler beim Ermitteln der Save-Ordner.' });
  }
});

app.post('/api/pick-directory', async (_req, res) => {
  if (process.platform !== 'win32') {
    res.status(400).json({ error: 'Der Ordnerdialog ist nur unter Windows verfügbar.' });
    return;
  }

  const script = [
    'Add-Type -AssemblyName System.Windows.Forms',
    "$dialog = New-Object System.Windows.Forms.FolderBrowserDialog",
    "$dialog.Description = 'COTW Save-Ordner auswählen'",
    '$dialog.ShowNewFolderButton = $false',
    'if ($dialog.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) {',
    '  [Console]::OutputEncoding = [System.Text.Encoding]::UTF8',
    '  Write-Output $dialog.SelectedPath',
    '}',
  ].join('; ');

  try {
    const { stdout } = await execFileAsync('powershell.exe', ['-NoProfile', '-Command', script], {
      maxBuffer: 1024 * 1024,
    });
    const selectedPath = stdout.trim();
    if (!selectedPath) {
      res.status(400).json({ error: 'Kein Ordner ausgewählt.' });
      return;
    }
    res.json({ selectedPath });
  } catch (error: any) {
    res.status(500).json({ error: error?.message ?? 'Ordnerdialog konnte nicht geöffnet werden.' });
  }
});

app.post('/api/scan-dir', async (req, res) => {
  const saveDir = String(req.body?.saveDir ?? '').trim();
  if (!saveDir) {
    res.status(400).json({ error: 'saveDir fehlt.' });
    return;
  }

  try {
    const result = await runPythonBackend<Record<string, unknown>>(['scan-dir', saveDir]);
    if (!result.ok) {
      res.status(400).json(result.data);
      return;
    }
    res.json(result.data);
  } catch (error: any) {
    res.status(500).json({ error: error?.message ?? 'Ordner konnte nicht geladen werden.' });
  }
});

app.post('/api/load-save', async (req, res) => {
  const filePath = String(req.body?.filePath ?? '').trim();
  if (!filePath) {
    res.status(400).json({ error: 'filePath fehlt.' });
    return;
  }

  try {
    const result = await runPythonBackend<Record<string, unknown>>(['load-save', filePath]);
    if (!result.ok) {
      res.status(400).json(result.data);
      return;
    }
    res.json(result.data);
  } catch (error: any) {
    res.status(500).json({ error: error?.message ?? 'Save-Datei konnte nicht geladen werden.' });
  }
});

app.post('/api/save-save', async (req, res) => {
  const filePath = String(req.body?.filePath ?? '').trim();
  const payload = req.body?.payload;
  if (!filePath || !payload) {
    res.status(400).json({ error: 'filePath oder payload fehlt.' });
    return;
  }

  let tempFile = '';
  try {
    tempFile = await writeTempPayload(payload);
    const result = await runPythonBackend<Record<string, unknown>>(['save-save', filePath, tempFile]);
    if (!result.ok) {
      res.status(400).json(result.data);
      return;
    }
    res.json(result.data);
  } catch (error: any) {
    res.status(500).json({ error: error?.message ?? 'Save-Datei konnte nicht gespeichert werden.' });
  } finally {
    if (tempFile) {
      await cleanupTempPayload(tempFile);
    }
  }
});

app.get('*', (_req, res) => {
  res.sendFile(path.join(distDir, 'index.html'));
});

app.listen(port, async () => {
  const url = `http://127.0.0.1:${port}`;
  console.log(`COTW Save Editor läuft unter ${url}`);
  await openBrowser(url);
});
