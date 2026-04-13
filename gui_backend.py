from __future__ import annotations

import argparse
from datetime import datetime
import json
from pathlib import Path
from typing import Any

from adf_parser import dump_adf_to_json, load_and_parse_save, repack_save_from_json


BACKUP_DIR_NAME = "_cotw_editor_backups"
DEFAULT_RELATIVE_SAVE_PATH = Path("Avalanche Studios") / "COTW" / "Saves"


def emit(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False))


def _documents_candidates() -> list[Path]:
    home = Path.home()
    candidates = [
        home / "Documents",
        home / "OneDrive" / "Documents",
        Path("F:/Dokumente"),
        Path("F:/Documents"),
        Path("D:/Dokumente"),
        Path("D:/Documents"),
        Path("C:/Users/Public/Documents"),
    ]

    unique: list[Path] = []
    seen: set[str] = set()
    for path in candidates:
        key = str(path).lower()
        if key in seen:
            continue
        seen.add(key)
        unique.append(path)
    return unique


def discover_save_dirs() -> dict[str, Any]:
    roots: list[Path] = []
    for documents_dir in _documents_candidates():
        save_root = documents_dir / DEFAULT_RELATIVE_SAVE_PATH
        if save_root.exists() and save_root.is_dir():
            roots.append(save_root)

    roots_unique: list[Path] = []
    seen_roots: set[str] = set()
    for root in roots:
        key = str(root).lower()
        if key in seen_roots:
            continue
        seen_roots.add(key)
        roots_unique.append(root)

    candidates: list[str] = []
    default_dir = ""
    for root in roots_unique:
        child_dirs = sorted(path for path in root.iterdir() if path.is_dir())
        if child_dirs:
            for child in child_dirs:
                candidates.append(str(child))
            if not default_dir:
                default_dir = str(child_dirs[0])
        else:
            candidates.append(str(root))
            if not default_dir:
                default_dir = str(root)

    return {
        "defaultSaveDir": default_dir,
        "candidates": candidates,
        "roots": [str(path) for path in roots_unique],
    }


def summarize_file(file_path: Path) -> dict[str, Any]:
    stat = file_path.stat()
    return {
        "filePath": str(file_path),
        "fileName": file_path.name,
        "recognized": True,
        "fileSize": stat.st_size,
        "modifiedAt": datetime.fromtimestamp(stat.st_mtime).isoformat(timespec="seconds"),
        "isProfile": file_path.name == "thp_player_profile_adf",
        "isPlayerInfo": file_path.name == "playerinformation_adf",
    }


def scan_save_dir(save_dir: Path) -> dict[str, Any]:
    if not save_dir.exists() or not save_dir.is_dir():
        raise FileNotFoundError(f"Save-Ordner nicht gefunden: {save_dir}")

    files: list[dict[str, Any]] = []
    for path in sorted(save_dir.iterdir()):
        if not path.is_file():
            continue
        if path.name.startswith(".") or path.suffix.lower() in {".bak", ".json", ".tmp", ".log"}:
            continue
        files.append(summarize_file(path))

    return {
        "saveDir": str(save_dir),
        "fileCount": len(files),
        "files": files,
    }


def load_save_file(file_path: Path) -> dict[str, Any]:
    if not file_path.exists() or not file_path.is_file():
        raise FileNotFoundError(f"Save-Datei nicht gefunden: {file_path}")

    wrapper, adf = load_and_parse_save(file_path)
    payload = json.loads(dump_adf_to_json(adf))
    root = None
    if payload.get("instances") and isinstance(payload["instances"], list):
        first = payload["instances"][0]
        if isinstance(first, dict):
            value = first.get("value")
            if isinstance(value, dict):
                root = value

    return {
        "filePath": str(file_path),
        "fileName": file_path.name,
        "summary": {
            "wrapperMagic": wrapper.wrapper_magic,
            "wrapperVersion": wrapper.wrapper_version,
            "compressedSize": len(wrapper.compressed_payload),
            "decompressedSize": len(wrapper.decompressed_payload),
            "adfVariant": wrapper.adf_variant,
            "adfVersion": adf.version,
            "instanceCount": adf.instance_count,
            "typedefCount": adf.typedef_count,
            "stringhashCount": adf.stringhash_count,
            "comment": adf.comment,
            "instanceNames": [instance.name for instance in adf.instances],
        },
        "specialFields": {
            "cash": root.get("Cash") if isinstance(root, dict) else None,
            "level": root.get("Level") if isinstance(root, dict) else None,
            "hasEquipmentOwned": isinstance(root, dict) and isinstance(root.get("EquipmentOwned"), list),
            "hasWeaponData": isinstance(root, dict) and isinstance(root.get("WeaponData"), list),
        },
        "payload": payload,
    }


def _timestamp() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def save_edited_file(file_path: Path, payload_path: Path) -> dict[str, Any]:
    if not file_path.exists() or not file_path.is_file():
        raise FileNotFoundError(f"Save-Datei nicht gefunden: {file_path}")
    if not payload_path.exists() or not payload_path.is_file():
        raise FileNotFoundError(f"JSON-Payload nicht gefunden: {payload_path}")

    save_dir = file_path.parent
    backup_dir = save_dir / BACKUP_DIR_NAME / _timestamp()
    backup_dir.mkdir(parents=True, exist_ok=True)
    backup_path = backup_dir / file_path.name
    backup_path.write_bytes(file_path.read_bytes())

    repack_save_from_json(file_path, payload_path, file_path)

    return {
        "saved": True,
        "filePath": str(file_path),
        "backupPath": str(backup_path),
        "savedAt": datetime.now().isoformat(timespec="seconds"),
    }


def command_discover(_args: argparse.Namespace) -> int:
    emit(discover_save_dirs())
    return 0


def command_scan_dir(args: argparse.Namespace) -> int:
    emit(scan_save_dir(Path(args.save_dir)))
    return 0


def command_load_save(args: argparse.Namespace) -> int:
    emit(load_save_file(Path(args.file_path)))
    return 0


def command_save_save(args: argparse.Namespace) -> int:
    emit(save_edited_file(Path(args.file_path), Path(args.payload_path)))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Backend für den lokalen COTW Save Editor.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    discover = subparsers.add_parser("discover", help="Ermittle wahrscheinliche Save-Ordner.")
    discover.set_defaults(func=command_discover)

    scan_dir = subparsers.add_parser("scan-dir", help="Scanne alle Save-Dateien in einem Ordner.")
    scan_dir.add_argument("save_dir")
    scan_dir.set_defaults(func=command_scan_dir)

    load_save = subparsers.add_parser("load-save", help="Lade eine Save-Datei als JSON-Payload.")
    load_save.add_argument("file_path")
    load_save.set_defaults(func=command_load_save)

    save_save = subparsers.add_parser("save-save", help="Speichere eine bearbeitete Save-Datei und erstelle ein Backup.")
    save_save.add_argument("file_path")
    save_save.add_argument("payload_path")
    save_save.set_defaults(func=command_save_save)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        return args.func(args)
    except Exception as exc:
        emit({
            "error": str(exc),
            "errorType": exc.__class__.__name__,
        })
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
