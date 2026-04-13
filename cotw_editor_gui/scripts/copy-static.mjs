import { copyFile, mkdir } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const projectRoot = path.resolve(__dirname, '..');
const srcDir = path.join(projectRoot, 'src');
const distDir = path.join(projectRoot, 'dist');

await mkdir(distDir, { recursive: true });
await copyFile(path.join(srcDir, 'index.html'), path.join(distDir, 'index.html'));
await copyFile(path.join(srcDir, 'styles.css'), path.join(distDir, 'styles.css'));
