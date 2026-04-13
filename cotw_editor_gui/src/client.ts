type JsonValue = null | boolean | number | string | JsonValue[] | { [key: string]: JsonValue };

interface SaveSummary {
  filePath: string;
  fileName: string;
  recognized: boolean;
  error?: string;
  isProfile?: boolean;
  isPlayerInfo?: boolean;
  fileSize?: number;
  modifiedAt?: string;
}

interface ScanResponse {
  saveDir: string;
  fileCount: number;
  files: SaveSummary[];
}

interface LoadResponse {
  filePath: string;
  fileName: string;
  summary: Record<string, JsonValue>;
  specialFields: {
    cash?: number | null;
    level?: number | null;
    hasEquipmentOwned?: boolean;
    hasWeaponData?: boolean;
  };
  payload: JsonValue;
}

const EMPTY_WEAPON_DATA_ENTRY = {
  EquipmentHash: 0,
  PurchaseTimestamp: 0,
  ShotsFired: 0,
  ShotsMissed: 0,
  TotalKills: 0,
  TotalOneShotKills: 0,
  RecordKillScore: 0,
  RecordKillSpecies: 0,
  FurthestVitalOrganShotDistance: -1,
  WeaponSkinHashes: [0, 0, 0],
};

const state = {
  saveDir: '',
  files: [] as SaveSummary[],
  activeFilePath: '',
  activeFileName: '',
  originalJson: '',
  currentJson: '',
  activeSummary: {} as Record<string, JsonValue>,
  dirty: false,
};

const saveDirInput = document.querySelector<HTMLInputElement>('#saveDirInput')!;
const discoveredList = document.querySelector<HTMLDataListElement>('#discoveredDirs')!;
const fileList = document.querySelector<HTMLDivElement>('#fileList')!;
const editor = document.querySelector<HTMLTextAreaElement>('#jsonEditor')!;
const statusBox = document.querySelector<HTMLDivElement>('#statusBox')!;
const metadataGrid = document.querySelector<HTMLDivElement>('#metadataGrid')!;
const fileTitle = document.querySelector<HTMLHeadingElement>('#fileTitle')!;
const fileSubtitle = document.querySelector<HTMLParagraphElement>('#fileSubtitle')!;
const dirtyBadge = document.querySelector<HTMLSpanElement>('#dirtyBadge')!;
const saveButton = document.querySelector<HTMLButtonElement>('#saveButton')!;
const reloadButton = document.querySelector<HTMLButtonElement>('#reloadButton')!;
const maxCashButton = document.querySelector<HTMLButtonElement>('#maxCashButton')!;
const zeroWeaponsButton = document.querySelector<HTMLButtonElement>('#zeroWeaponsButton')!;
const formatButton = document.querySelector<HTMLButtonElement>('#formatButton')!;
const scanButton = document.querySelector<HTMLButtonElement>('#scanButton')!;
const autoDetectButton = document.querySelector<HTMLButtonElement>('#autoDetectButton')!;
const pickFolderButton = document.querySelector<HTMLButtonElement>('#pickFolderButton')!;
const filterInput = document.querySelector<HTMLInputElement>('#filterInput')!;

function setStatus(message: string, tone: 'info' | 'success' | 'error' = 'info'): void {
  statusBox.textContent = message;
  statusBox.dataset.tone = tone;
}

async function apiGet<T>(url: string): Promise<T> {
  const response = await fetch(url);
  const data = await response.json();
  if (!response.ok) {
    throw new Error(String((data as { error?: string }).error ?? 'Unbekannter Fehler'));
  }
  return data as T;
}

async function apiPost<T>(url: string, body: unknown): Promise<T> {
  const response = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  const data = await response.json();
  if (!response.ok) {
    throw new Error(String((data as { error?: string }).error ?? 'Unbekannter Fehler'));
  }
  return data as T;
}

function updateDirtyState(isDirty: boolean): void {
  state.dirty = isDirty;
  dirtyBadge.hidden = !isDirty;
  saveButton.disabled = !state.activeFilePath;
}

function parseEditorJson(): JsonValue {
  return JSON.parse(editor.value) as JsonValue;
}

function stringifyJson(value: JsonValue): string {
  return JSON.stringify(value, null, 2);
}

function getProfileRoot(payload: JsonValue): Record<string, JsonValue> {
  if (!payload || typeof payload !== 'object' || Array.isArray(payload)) {
    throw new Error('Die Payload ist kein gültiges JSON-Objekt.');
  }
  const instances = (payload as { instances?: JsonValue }).instances;
  if (!Array.isArray(instances) || instances.length === 0) {
    throw new Error('Die Payload enthält keine Instanzen.');
  }
  const first = instances[0];
  if (!first || typeof first !== 'object' || Array.isArray(first)) {
    throw new Error('Die erste Instanz ist ungültig.');
  }
  const root = (first as { value?: JsonValue }).value;
  if (!root || typeof root !== 'object' || Array.isArray(root)) {
    throw new Error('Die Instanz enthält kein bearbeitbares Root-Objekt.');
  }
  return root as Record<string, JsonValue>;
}

function applyMaxCash(): void {
  const payload = parseEditorJson();
  const root = getProfileRoot(payload);
  if (typeof root.Cash !== 'number') {
    throw new Error('Dieses Save enthält kein Feld `Cash`.');
  }
  root.Cash = 999_999_999;
  editor.value = stringifyJson(payload);
  updateDirtyState(true);
  setStatus('Cash wurde auf 999.999.999 gesetzt.', 'success');
}

function zeroNumberArray(values: JsonValue, fieldName: string): number[] {
  if (!Array.isArray(values)) {
    throw new Error(`Feld ${fieldName} ist keine Liste.`);
  }
  return values.map(() => 0);
}

function applyZeroWeapons(): void {
  const payload = parseEditorJson();
  const root = getProfileRoot(payload);

  root.EquipmentOwned = zeroNumberArray(root.EquipmentOwned, 'EquipmentOwned');
  root.EquipmentAmount = zeroNumberArray(root.EquipmentAmount, 'EquipmentAmount');
  root.EquipmentBackPack = zeroNumberArray(root.EquipmentBackPack, 'EquipmentBackPack');

  if (!Array.isArray(root.WeaponData)) {
    throw new Error('Feld WeaponData ist keine Liste.');
  }
  root.WeaponData = root.WeaponData.map(() => ({ ...EMPTY_WEAPON_DATA_ENTRY }));

  const loadoutInfo = root.LoadoutInfo;
  if (!loadoutInfo || typeof loadoutInfo !== 'object' || Array.isArray(loadoutInfo)) {
    throw new Error('Feld LoadoutInfo ist ungültig.');
  }

  const loadoutData = (loadoutInfo as { LoadoutData?: JsonValue }).LoadoutData;
  if (!Array.isArray(loadoutData)) {
    throw new Error('Feld LoadoutInfo.LoadoutData ist keine Liste.');
  }

  for (const loadout of loadoutData) {
    if (!loadout || typeof loadout !== 'object' || Array.isArray(loadout)) {
      continue;
    }
    const typedLoadout = loadout as { LoadoutEquipment?: JsonValue };
    if (Array.isArray(typedLoadout.LoadoutEquipment)) {
      typedLoadout.LoadoutEquipment = typedLoadout.LoadoutEquipment.map(() => 0);
    }
  }

  editor.value = stringifyJson(payload);
  updateDirtyState(true);
  setStatus('Waffen- und Ausrüstungsdaten wurden auf 0 gesetzt.', 'success');
}

function renderMetadata(summary: Record<string, JsonValue>): void {
  metadataGrid.innerHTML = '';
  const entries = Object.entries(summary);
  for (const [key, value] of entries) {
    const card = document.createElement('div');
    card.className = 'meta-card';

    const label = document.createElement('div');
    label.className = 'meta-label';
    label.textContent = key;

    const content = document.createElement('div');
    content.className = 'meta-value';
    content.textContent = Array.isArray(value) ? `${value.length} Einträge` : String(value ?? '—');

    card.append(label, content);
    metadataGrid.append(card);
  }
}

function renderFileList(): void {
  const filterText = filterInput.value.trim().toLowerCase();
  fileList.innerHTML = '';

  const visibleFiles = state.files.filter((file) => {
    if (!filterText) {
      return true;
    }
    return file.fileName.toLowerCase().includes(filterText);
  });

  if (!visibleFiles.length) {
    const empty = document.createElement('div');
    empty.className = 'empty-list';
    empty.textContent = 'Keine Dateien gefunden.';
    fileList.append(empty);
    return;
  }

  for (const file of visibleFiles) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'file-item';
    if (file.filePath === state.activeFilePath) {
      button.classList.add('active');
    }
    if (file.isProfile) {
      button.classList.add('important');
    }
    if (!file.recognized) {
      button.classList.add('broken');
    }

    const title = document.createElement('div');
    title.className = 'file-item-title';
    title.textContent = file.fileName;

    const meta = document.createElement('div');
    meta.className = 'file-item-meta';
    if (file.recognized) {
      const sizeText = typeof file.fileSize === 'number' ? `${Math.max(1, Math.round(file.fileSize / 1024))} KB` : 'unbekannte Größe';
      meta.textContent = `${sizeText}${file.modifiedAt ? ` • geändert: ${file.modifiedAt}` : ''}`;
    } else {
      meta.textContent = `Nicht lesbar: ${file.error ?? 'Unbekannter Fehler'}`;
    }

    const tags = document.createElement('div');
    tags.className = 'file-tags';
    if (file.isProfile) {
      const tag = document.createElement('span');
      tag.className = 'tag accent';
      tag.textContent = 'Cash / Profil';
      tags.append(tag);
    }
    if (file.isPlayerInfo) {
      const tag = document.createElement('span');
      tag.className = 'tag';
      tag.textContent = 'PlayerInfo';
      tags.append(tag);
    }

    button.append(title, meta, tags);
    button.addEventListener('click', async () => {
      if (!file.recognized) {
        setStatus(file.error ?? 'Datei konnte nicht gelesen werden.', 'error');
        return;
      }
      await loadSaveFile(file.filePath);
    });

    fileList.append(button);
  }
}

async function loadSaveFile(filePath: string): Promise<void> {
  if (state.dirty && !window.confirm('Ungespeicherte Änderungen verwerfen?')) {
    return;
  }

  setStatus('Datei wird geladen ...');
  const data = await apiPost<LoadResponse>('/api/load-save', { filePath });
  state.activeFilePath = data.filePath;
  state.activeFileName = data.fileName;
  state.activeSummary = data.summary;
  state.originalJson = stringifyJson(data.payload);
  state.currentJson = state.originalJson;
  editor.value = state.currentJson;
  fileTitle.textContent = data.fileName;
  fileSubtitle.textContent = data.filePath;
  renderMetadata(data.summary);
  updateDirtyState(false);
  renderFileList();
  setStatus('Save-Datei geladen.', 'success');
}

async function scanSaveDirectory(saveDir: string): Promise<void> {
  const cleanDir = saveDir.trim();
  if (!cleanDir) {
    throw new Error('Bitte zuerst einen Save-Ordner eingeben.');
  }

  setStatus('Save-Ordner wird gescannt ...');
  const data = await apiPost<ScanResponse>('/api/scan-dir', { saveDir: cleanDir });
  state.saveDir = data.saveDir;
  state.files = data.files;
  state.activeFilePath = '';
  state.activeFileName = '';
  state.originalJson = '';
  state.currentJson = '';
  state.activeSummary = {};
  editor.value = '';
  fileTitle.textContent = 'Keine Datei geladen';
  fileSubtitle.textContent = 'Wähle links eine Save-Datei aus.';
  metadataGrid.innerHTML = '';
  updateDirtyState(false);
  renderFileList();
  setStatus(`${data.fileCount} Dateien im Save-Ordner gefunden.`, 'success');
}

async function discoverSaveDirectories(): Promise<void> {
  const data = await apiGet<{ defaultSaveDir?: string; candidates?: string[] }>('/api/discover');
  discoveredList.innerHTML = '';
  for (const candidate of data.candidates ?? []) {
    const option = document.createElement('option');
    option.value = candidate;
    discoveredList.append(option);
  }
  if (!saveDirInput.value && data.defaultSaveDir) {
    saveDirInput.value = data.defaultSaveDir;
  }
}

async function pickFolder(): Promise<void> {
  const data = await apiPost<{ selectedPath: string }>('/api/pick-directory', {});
  saveDirInput.value = data.selectedPath;
  setStatus('Ordner ausgewählt.', 'success');
}

async function saveCurrentFile(): Promise<void> {
  if (!state.activeFilePath) {
    throw new Error('Keine Save-Datei ausgewählt.');
  }

  const payload = parseEditorJson();
  setStatus('Save-Datei wird gespeichert ...');
  const data = await apiPost<{ backupPath: string; savedAt: string }>('/api/save-save', {
    filePath: state.activeFilePath,
    payload,
  });
  state.originalJson = stringifyJson(payload);
  updateDirtyState(false);
  setStatus(`Gespeichert. Backup: ${data.backupPath}`, 'success');
}

editor.addEventListener('input', () => {
  state.currentJson = editor.value;
  updateDirtyState(editor.value !== state.originalJson);
});

scanButton.addEventListener('click', async () => {
  try {
    await scanSaveDirectory(saveDirInput.value);
  } catch (error: any) {
    setStatus(error?.message ?? 'Ordner konnte nicht geladen werden.', 'error');
  }
});

autoDetectButton.addEventListener('click', async () => {
  try {
    await discoverSaveDirectories();
    if (saveDirInput.value) {
      await scanSaveDirectory(saveDirInput.value);
    } else {
      setStatus('Kein Save-Ordner automatisch gefunden.', 'error');
    }
  } catch (error: any) {
    setStatus(error?.message ?? 'Save-Ordner konnten nicht ermittelt werden.', 'error');
  }
});

pickFolderButton.addEventListener('click', async () => {
  try {
    await pickFolder();
  } catch (error: any) {
    setStatus(error?.message ?? 'Ordnerdialog fehlgeschlagen.', 'error');
  }
});

reloadButton.addEventListener('click', async () => {
  try {
    if (!state.activeFilePath) {
      throw new Error('Keine Datei geladen.');
    }
    await loadSaveFile(state.activeFilePath);
  } catch (error: any) {
    setStatus(error?.message ?? 'Datei konnte nicht neu geladen werden.', 'error');
  }
});

formatButton.addEventListener('click', () => {
  try {
    const payload = parseEditorJson();
    editor.value = stringifyJson(payload);
    updateDirtyState(editor.value !== state.originalJson);
    setStatus('JSON formatiert.', 'success');
  } catch (error: any) {
    setStatus(error?.message ?? 'JSON konnte nicht formatiert werden.', 'error');
  }
});

maxCashButton.addEventListener('click', () => {
  try {
    applyMaxCash();
  } catch (error: any) {
    setStatus(error?.message ?? 'Cash konnte nicht gesetzt werden.', 'error');
  }
});

zeroWeaponsButton.addEventListener('click', () => {
  try {
    applyZeroWeapons();
  } catch (error: any) {
    setStatus(error?.message ?? 'Waffen konnten nicht zurückgesetzt werden.', 'error');
  }
});

saveButton.addEventListener('click', async () => {
  try {
    await saveCurrentFile();
  } catch (error: any) {
    setStatus(error?.message ?? 'Speichern fehlgeschlagen.', 'error');
  }
});

filterInput.addEventListener('input', () => {
  renderFileList();
});

window.addEventListener('beforeunload', (event) => {
  if (!state.dirty) {
    return;
  }
  event.preventDefault();
  event.returnValue = '';
});

async function init(): Promise<void> {
  setStatus('Editor wird initialisiert ...');
  try {
    await discoverSaveDirectories();
    if (saveDirInput.value) {
      await scanSaveDirectory(saveDirInput.value);
    } else {
      setStatus('Kein Save-Ordner gefunden. Bitte Pfad eingeben oder auswählen.', 'info');
    }
  } catch (error: any) {
    setStatus(error?.message ?? 'Initialisierung fehlgeschlagen.', 'error');
  }
}

void init();
