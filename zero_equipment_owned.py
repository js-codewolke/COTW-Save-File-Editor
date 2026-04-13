from __future__ import annotations

import argparse
import json
from pathlib import Path


EMPTY_WEAPON_DATA_ENTRY = {
    "EquipmentHash": 0,
    "PurchaseTimestamp": 0,
    "ShotsFired": 0,
    "ShotsMissed": 0,
    "TotalKills": 0,
    "TotalOneShotKills": 0,
    "RecordKillScore": 0.0,
    "RecordKillSpecies": 0,
    "FurthestVitalOrganShotDistance": -1.0,
    "WeaponSkinHashes": [0, 0, 0],
}


def _get_root(data: dict) -> dict:
    instances = data.get("instances")
    if not isinstance(instances, list) or not instances:
        raise ValueError("JSON enthält keine 'instances'")

    root = instances[0].get("value")
    if not isinstance(root, dict):
        raise ValueError("'instances[0].value' fehlt oder ist ungültig")
    return root


def _zero_list_field(root: dict, field_name: str) -> int:
    values = root.get(field_name)
    if not isinstance(values, list):
        raise ValueError(f"'{field_name}' fehlt oder ist keine Liste")
    count = len(values)
    root[field_name] = [0] * count
    return count


def zero_profile_equipment(data: dict) -> dict[str, int]:
    root = _get_root(data)

    changed = {
        "EquipmentOwned": _zero_list_field(root, "EquipmentOwned"),
        "EquipmentAmount": _zero_list_field(root, "EquipmentAmount"),
        "EquipmentBackPack": _zero_list_field(root, "EquipmentBackPack"),
        "WeaponData": 0,
        "LoadoutEquipment": 0,
    }

    weapon_data = root.get("WeaponData")
    if not isinstance(weapon_data, list):
        raise ValueError("'WeaponData' fehlt oder ist keine Liste")
    changed["WeaponData"] = len(weapon_data)
    root["WeaponData"] = [dict(EMPTY_WEAPON_DATA_ENTRY) for _ in weapon_data]

    loadout_info = root.get("LoadoutInfo")
    if not isinstance(loadout_info, dict):
        raise ValueError("'LoadoutInfo' fehlt oder ist kein Objekt")

    loadout_data = loadout_info.get("LoadoutData")
    if not isinstance(loadout_data, list):
        raise ValueError("'LoadoutInfo.LoadoutData' fehlt oder ist keine Liste")

    loadout_equipment_entries = 0
    for loadout in loadout_data:
        if not isinstance(loadout, dict):
            continue
        equipment = loadout.get("LoadoutEquipment")
        if isinstance(equipment, list):
            loadout_equipment_entries += len(equipment)
            loadout["LoadoutEquipment"] = [0] * len(equipment)

    changed["LoadoutEquipment"] = loadout_equipment_entries
    return changed


def main() -> int:
    parser = argparse.ArgumentParser(description="Setzt Ausrüstungsdaten im COTW-Profil auf 0 zurück.")
    parser.add_argument("json_file", help="Pfad zur entpackten JSON-Datei")
    parser.add_argument("--output", help="Optionaler Ausgabepfad. Ohne Angabe wird die Datei direkt überschrieben.")
    parser.add_argument("--no-backup", action="store_true", help="Kein .bak-Backup anlegen beim direkten Überschreiben")
    args = parser.parse_args()

    json_path = Path(args.json_file)
    output_path = Path(args.output) if args.output else json_path

    data = json.loads(json_path.read_text(encoding="utf-8"))
    changed = zero_profile_equipment(data)

    if output_path == json_path and not args.no_backup:
        backup_path = json_path.with_suffix(json_path.suffix + ".bak")
        backup_path.write_bytes(json_path.read_bytes())

    output_path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    print("Zurückgesetzt:")
    for key, value in changed.items():
        print(f"- {key}: {value}")
    print(f"Geschrieben nach: {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
