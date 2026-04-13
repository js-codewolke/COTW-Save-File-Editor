"use strict";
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
    files: [],
    activeFilePath: '',
    activeFileName: '',
    originalJson: '',
    currentJson: '',
    activeSummary: {},
    dirty: false,
};
const saveDirInput = document.querySelector('#saveDirInput');
const discoveredList = document.querySelector('#discoveredDirs');
const fileList = document.querySelector('#fileList');
const editor = document.querySelector('#jsonEditor');
const statusBox = document.querySelector('#statusBox');
const metadataGrid = document.querySelector('#metadataGrid');
const fileTitle = document.querySelector('#fileTitle');
const fileSubtitle = document.querySelector('#fileSubtitle');
const dirtyBadge = document.querySelector('#dirtyBadge');
const saveButton = document.querySelector('#saveButton');
const reloadButton = document.querySelector('#reloadButton');
const maxCashButton = document.querySelector('#maxCashButton');
const zeroWeaponsButton = document.querySelector('#zeroWeaponsButton');
const formatButton = document.querySelector('#formatButton');
const scanButton = document.querySelector('#scanButton');
const autoDetectButton = document.querySelector('#autoDetectButton');
const pickFolderButton = document.querySelector('#pickFolderButton');
const filterInput = document.querySelector('#filterInput');
function setStatus(message, tone = 'info') {
    statusBox.textContent = message;
    statusBox.dataset.tone = tone;
}
async function apiGet(url) {
    const response = await fetch(url);
    const data = await response.json();
    if (!response.ok) {
        throw new Error(String(data.error ?? 'Unbekannter Fehler'));
    }
    return data;
}
async function apiPost(url, body) {
    const response = await fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
    });
    const data = await response.json();
    if (!response.ok) {
        throw new Error(String(data.error ?? 'Unbekannter Fehler'));
    }
    return data;
}
function updateDirtyState(isDirty) {
    state.dirty = isDirty;
    dirtyBadge.hidden = !isDirty;
    saveButton.disabled = !state.activeFilePath;
}
function parseEditorJson() {
    return JSON.parse(editor.value);
}
function stringifyJson(value) {
    return JSON.stringify(value, null, 2);
}
function getProfileRoot(payload) {
    if (!payload || typeof payload !== 'object' || Array.isArray(payload)) {
        throw new Error('Die Payload ist kein gültiges JSON-Objekt.');
    }
    const instances = payload.instances;
    if (!Array.isArray(instances) || instances.length === 0) {
        throw new Error('Die Payload enthält keine Instanzen.');
    }
    const first = instances[0];
    if (!first || typeof first !== 'object' || Array.isArray(first)) {
        throw new Error('Die erste Instanz ist ungültig.');
    }
    const root = first.value;
    if (!root || typeof root !== 'object' || Array.isArray(root)) {
        throw new Error('Die Instanz enthält kein bearbeitbares Root-Objekt.');
    }
    return root;
}
function applyMaxCash() {
    const payload = parseEditorJson();
    const root = getProfileRoot(payload);
    if (typeof root.Cash !== 'number') {
        throw new Error('Dieses Save enthält kein Feld `Cash`.');
    }
    root.Cash = 999999999;
    editor.value = stringifyJson(payload);
    updateDirtyState(true);
    setStatus('Cash wurde auf 999.999.999 gesetzt.', 'success');
}
function zeroNumberArray(values, fieldName) {
    if (!Array.isArray(values)) {
        throw new Error(`Feld ${fieldName} ist keine Liste.`);
    }
    return values.map(() => 0);
}
function applyZeroWeapons() {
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
    const loadoutData = loadoutInfo.LoadoutData;
    if (!Array.isArray(loadoutData)) {
        throw new Error('Feld LoadoutInfo.LoadoutData ist keine Liste.');
    }
    for (const loadout of loadoutData) {
        if (!loadout || typeof loadout !== 'object' || Array.isArray(loadout)) {
            continue;
        }
        const typedLoadout = loadout;
        if (Array.isArray(typedLoadout.LoadoutEquipment)) {
            typedLoadout.LoadoutEquipment = typedLoadout.LoadoutEquipment.map(() => 0);
        }
    }
    editor.value = stringifyJson(payload);
    updateDirtyState(true);
    setStatus('Waffen- und Ausrüstungsdaten wurden auf 0 gesetzt.', 'success');
}
function renderMetadata(summary) {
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
function renderFileList() {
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
        }
        else {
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
async function loadSaveFile(filePath) {
    if (state.dirty && !window.confirm('Ungespeicherte Änderungen verwerfen?')) {
        return;
    }
    setStatus('Datei wird geladen ...');
    const data = await apiPost('/api/load-save', { filePath });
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
async function scanSaveDirectory(saveDir) {
    const cleanDir = saveDir.trim();
    if (!cleanDir) {
        throw new Error('Bitte zuerst einen Save-Ordner eingeben.');
    }
    setStatus('Save-Ordner wird gescannt ...');
    const data = await apiPost('/api/scan-dir', { saveDir: cleanDir });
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
async function discoverSaveDirectories() {
    const data = await apiGet('/api/discover');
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
async function pickFolder() {
    const data = await apiPost('/api/pick-directory', {});
    saveDirInput.value = data.selectedPath;
    setStatus('Ordner ausgewählt.', 'success');
}
async function saveCurrentFile() {
    if (!state.activeFilePath) {
        throw new Error('Keine Save-Datei ausgewählt.');
    }
    const payload = parseEditorJson();
    setStatus('Save-Datei wird gespeichert ...');
    const data = await apiPost('/api/save-save', {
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
    }
    catch (error) {
        setStatus(error?.message ?? 'Ordner konnte nicht geladen werden.', 'error');
    }
});
autoDetectButton.addEventListener('click', async () => {
    try {
        await discoverSaveDirectories();
        if (saveDirInput.value) {
            await scanSaveDirectory(saveDirInput.value);
        }
        else {
            setStatus('Kein Save-Ordner automatisch gefunden.', 'error');
        }
    }
    catch (error) {
        setStatus(error?.message ?? 'Save-Ordner konnten nicht ermittelt werden.', 'error');
    }
});
pickFolderButton.addEventListener('click', async () => {
    try {
        await pickFolder();
    }
    catch (error) {
        setStatus(error?.message ?? 'Ordnerdialog fehlgeschlagen.', 'error');
    }
});
reloadButton.addEventListener('click', async () => {
    try {
        if (!state.activeFilePath) {
            throw new Error('Keine Datei geladen.');
        }
        await loadSaveFile(state.activeFilePath);
    }
    catch (error) {
        setStatus(error?.message ?? 'Datei konnte nicht neu geladen werden.', 'error');
    }
});
formatButton.addEventListener('click', () => {
    try {
        const payload = parseEditorJson();
        editor.value = stringifyJson(payload);
        updateDirtyState(editor.value !== state.originalJson);
        setStatus('JSON formatiert.', 'success');
    }
    catch (error) {
        setStatus(error?.message ?? 'JSON konnte nicht formatiert werden.', 'error');
    }
});
maxCashButton.addEventListener('click', () => {
    try {
        applyMaxCash();
    }
    catch (error) {
        setStatus(error?.message ?? 'Cash konnte nicht gesetzt werden.', 'error');
    }
});
zeroWeaponsButton.addEventListener('click', () => {
    try {
        applyZeroWeapons();
    }
    catch (error) {
        setStatus(error?.message ?? 'Waffen konnten nicht zurückgesetzt werden.', 'error');
    }
});
saveButton.addEventListener('click', async () => {
    try {
        await saveCurrentFile();
    }
    catch (error) {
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
async function init() {
    setStatus('Editor wird initialisiert ...');
    try {
        await discoverSaveDirectories();
        if (saveDirInput.value) {
            await scanSaveDirectory(saveDirInput.value);
        }
        else {
            setStatus('Kein Save-Ordner gefunden. Bitte Pfad eingeben oder auswählen.', 'info');
        }
    }
    catch (error) {
        setStatus(error?.message ?? 'Initialisierung fehlgeschlagen.', 'error');
    }
}
void init();
