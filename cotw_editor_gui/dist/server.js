"use strict";
var __importDefault = (this && this.__importDefault) || function (mod) {
    return (mod && mod.__esModule) ? mod : { "default": mod };
};
Object.defineProperty(exports, "__esModule", { value: true });
const express_1 = __importDefault(require("express"));
const promises_1 = __importDefault(require("node:fs/promises"));
const node_path_1 = __importDefault(require("node:path"));
const node_os_1 = __importDefault(require("node:os"));
const node_child_process_1 = require("node:child_process");
const node_util_1 = require("node:util");
const execAsync = (0, node_util_1.promisify)(node_child_process_1.exec);
const execFileAsync = (0, node_util_1.promisify)(node_child_process_1.execFile);
const app = (0, express_1.default)();
const port = Number(process.env.PORT ?? 3210);
const distDir = node_path_1.default.resolve(__dirname);
const projectRoot = node_path_1.default.resolve(distDir, '..');
const toolsRoot = node_path_1.default.resolve(projectRoot, '..');
const pythonBackend = node_path_1.default.resolve(toolsRoot, 'gui_backend.py');
app.use(express_1.default.json({ limit: '50mb' }));
app.use(express_1.default.static(distDir));
async function runPythonBackend(args) {
    const attempts = process.platform === 'win32'
        ? [
            { command: 'py', args: ['-3', pythonBackend, ...args] },
            { command: 'py', args: [pythonBackend, ...args] },
            { command: 'python', args: [pythonBackend, ...args] },
        ]
        : [{ command: 'python3', args: [pythonBackend, ...args] }, { command: 'python', args: [pythonBackend, ...args] }];
    let lastError;
    for (const attempt of attempts) {
        try {
            const { stdout } = await execFileAsync(attempt.command, attempt.args, {
                cwd: toolsRoot,
                maxBuffer: 50 * 1024 * 1024,
            });
            const text = stdout.trim();
            const data = text ? JSON.parse(text) : {};
            return { ok: true, data };
        }
        catch (error) {
            lastError = error;
            const stdout = error?.stdout?.trim();
            if (stdout) {
                try {
                    const parsed = JSON.parse(stdout);
                    return { ok: false, data: parsed };
                }
                catch {
                    // continue to next attempt
                }
            }
        }
    }
    throw lastError;
}
async function writeTempPayload(payload) {
    const tempDir = await promises_1.default.mkdtemp(node_path_1.default.join(node_os_1.default.tmpdir(), 'cotw-editor-'));
    const tempFile = node_path_1.default.join(tempDir, 'payload.json');
    await promises_1.default.writeFile(tempFile, JSON.stringify(payload, null, 2), 'utf-8');
    return tempFile;
}
async function cleanupTempPayload(tempFile) {
    try {
        await promises_1.default.rm(node_path_1.default.dirname(tempFile), { recursive: true, force: true });
    }
    catch {
        // ignore cleanup errors
    }
}
async function openBrowser(url) {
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
    }
    catch {
        // ignore browser launch issues
    }
}
app.get('/api/health', (_req, res) => {
    res.json({ ok: true });
});
app.get('/api/discover', async (_req, res) => {
    try {
        const result = await runPythonBackend(['discover']);
        if (!result.ok) {
            res.status(400).json(result.data);
            return;
        }
        res.json(result.data);
    }
    catch (error) {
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
    }
    catch (error) {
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
        const result = await runPythonBackend(['scan-dir', saveDir]);
        if (!result.ok) {
            res.status(400).json(result.data);
            return;
        }
        res.json(result.data);
    }
    catch (error) {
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
        const result = await runPythonBackend(['load-save', filePath]);
        if (!result.ok) {
            res.status(400).json(result.data);
            return;
        }
        res.json(result.data);
    }
    catch (error) {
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
        const result = await runPythonBackend(['save-save', filePath, tempFile]);
        if (!result.ok) {
            res.status(400).json(result.data);
            return;
        }
        res.json(result.data);
    }
    catch (error) {
        res.status(500).json({ error: error?.message ?? 'Save-Datei konnte nicht gespeichert werden.' });
    }
    finally {
        if (tempFile) {
            await cleanupTempPayload(tempFile);
        }
    }
});
app.get('*', (_req, res) => {
    res.sendFile(node_path_1.default.join(distDir, 'index.html'));
});
app.listen(port, async () => {
    const url = `http://127.0.0.1:${port}`;
    console.log(`COTW Save Editor läuft unter ${url}`);
    await openBrowser(url);
});
