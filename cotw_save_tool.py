from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
from typing import Any

from adf_parser import AdfParseError, load_and_parse_save, dump_adf_to_json, repack_save_from_json


DEFAULT_SAVE_DIR = Path(r"F:\Dokumente\Avalanche Studios\COTW\Saves\76561197960270388")
PROFILE_FILE = "thp_player_profile_adf"
PLAYER_INFO_FILE = "playerinformation_adf"


def make_serializable(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: make_serializable(v) for k, v in value.items()}
    if isinstance(value, list):
        return [make_serializable(v) for v in value]
    return value


def summarize_file(file_path: Path) -> dict[str, Any]:
    wrapper, adf = load_and_parse_save(file_path)
    return {
        "file": str(file_path),
        "wrapper_magic": wrapper.wrapper_magic,
        "wrapper_version": wrapper.wrapper_version,
        "compressed_size": len(wrapper.compressed_payload),
        "decompressed_size": len(wrapper.decompressed_payload),
        "adf_variant": wrapper.adf_variant,
        "adf_version": adf.version,
        "instance_count": adf.instance_count,
        "typedef_count": adf.typedef_count,
        "stringhash_count": adf.stringhash_count,
        "instance_names": [instance.name for instance in adf.instances],
    }


def command_scan(args: argparse.Namespace) -> int:
    save_dir = Path(args.save_dir)
    files = sorted(path for path in save_dir.iterdir() if path.is_file())
    summaries = []
    for path in files:
        try:
            summaries.append(summarize_file(path))
        except Exception as exc:
            summaries.append({"file": str(path), "error": str(exc)})
    print(json.dumps(summaries, indent=2, ensure_ascii=False))
    return 0


def command_unpack(args: argparse.Namespace) -> int:
    file_path = Path(args.file)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    wrapper, adf = load_and_parse_save(file_path)

    raw_out = output_dir / f"{file_path.name}.decompressed.bin"
    adf_out = output_dir / f"{file_path.name}.adf"
    json_out = output_dir / f"{file_path.name}.json"

    raw_out.write_bytes(wrapper.decompressed_payload)
    adf_out.write_bytes(wrapper.adf_payload)
    json_out.write_text(dump_adf_to_json(adf), encoding="utf-8")

    print(json.dumps(
        {
            "file": str(file_path),
            "raw_out": str(raw_out),
            "adf_out": str(adf_out),
            "json_out": str(json_out),
            "adf_variant": wrapper.adf_variant,
            "instances": [instance.name for instance in adf.instances],
        },
        indent=2,
        ensure_ascii=False,
    ))
    return 0


def find_profile_root(save_dir: Path, file_name: str) -> dict[str, Any]:
    _, adf = load_and_parse_save(save_dir / file_name)
    if not adf.values:
        raise AdfParseError(f"No instances found in {file_name}")
    return adf.values[0]["value"]


def command_profile_report(args: argparse.Namespace) -> int:
    save_dir = Path(args.save_dir)
    root = find_profile_root(save_dir, PROFILE_FILE)

    owned = root.get("EquipmentOwned", [])
    amounts = root.get("EquipmentAmount", [])
    backpack = root.get("EquipmentBackPack", [])
    given_dlc = root.get("GivenDLCItems", [])
    loadout = root.get("LoadoutInfo", {})
    weapon_data = root.get("WeaponData", [])

    hash_texts = []
    for entry in owned:
        if isinstance(entry, dict):
            hash_texts.append(entry.get("text") or entry.get("hash_hex"))
        else:
            hash_texts.append(str(entry))

    report = {
        "cash": root.get("Cash"),
        "level": root.get("Level"),
        "skill_points": root.get("SkillPoints"),
        "perk_points": root.get("PerkPoints"),
        "equipped_backpack": root.get("EquippedBackpackHash"),
        "equipment_owned_count": len(owned),
        "equipment_amount_count": len(amounts),
        "equipment_backpack_count": len(backpack),
        "given_dlc_count": len(given_dlc),
        "weapon_data_count": len(weapon_data),
        "top_owned_hashes": Counter(hash_texts).most_common(40),
        "loadout_keys": sorted(loadout.keys()) if isinstance(loadout, dict) else None,
        "loadout_preview": make_serializable(loadout),
        "first_owned_entries": make_serializable(owned[:25]),
        "first_amount_entries": make_serializable(amounts[:25]),
        "first_backpack_entries": make_serializable(backpack[:25]),
        "first_weapon_data_entries": make_serializable(weapon_data[:20]),
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


def command_playerinfo_report(args: argparse.Namespace) -> int:
    save_dir = Path(args.save_dir)
    root = find_profile_root(save_dir, PLAYER_INFO_FILE)
    report = {
        "keys": sorted(root.keys()),
        "values": make_serializable(root),
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


def command_repack(args: argparse.Namespace) -> int:
    source_save = Path(args.source_save)
    edited_json = Path(args.edited_json)
    output_save = Path(args.output_save)
    result = repack_save_from_json(source_save, edited_json, output_save)
    print(json.dumps({
        "source_save": str(source_save),
        "edited_json": str(edited_json),
        "output_save": str(result),
    }, indent=2, ensure_ascii=False))
    return 0


def command_repack_inplace(args: argparse.Namespace) -> int:
    source_save = Path(args.source_save)
    edited_json = Path(args.edited_json)
    backup_path = source_save.with_name(source_save.name + ".bak")
    if backup_path.exists() and not args.overwrite_backup:
        raise AdfParseError(f"Backup already exists: {backup_path}")
    backup_path.write_bytes(source_save.read_bytes())
    repack_save_from_json(source_save, edited_json, source_save)
    print(json.dumps({
        "source_save": str(source_save),
        "edited_json": str(edited_json),
        "backup": str(backup_path),
        "repacked_inplace": True,
    }, indent=2, ensure_ascii=False))
    return 0


def normalize_hash_list(values: list[Any]) -> list[int]:
    normalized: list[int] = []
    for value in values:
        if isinstance(value, int):
            normalized.append(value)
        elif isinstance(value, dict):
            if isinstance(value.get("hash"), int):
                normalized.append(value["hash"])
            elif isinstance(value.get("EquipmentHash"), int):
                normalized.append(value["EquipmentHash"])
    return normalized


def command_compare_profiles(args: argparse.Namespace) -> int:
    before_root = find_profile_root(Path(args.before_save_dir), PROFILE_FILE)
    after_root = find_profile_root(Path(args.after_save_dir), PROFILE_FILE)

    before_owned = Counter(normalize_hash_list(before_root.get("EquipmentOwned", [])))
    after_owned = Counter(normalize_hash_list(after_root.get("EquipmentOwned", [])))
    before_backpack = Counter(normalize_hash_list(before_root.get("EquipmentBackPack", [])))
    after_backpack = Counter(normalize_hash_list(after_root.get("EquipmentBackPack", [])))
    before_weapons = Counter(normalize_hash_list(before_root.get("WeaponData", [])))
    after_weapons = Counter(normalize_hash_list(after_root.get("WeaponData", [])))

    def counter_delta(old: Counter[int], new: Counter[int]) -> dict[str, list[dict[str, int]]]:
        added = []
        removed = []
        for value in sorted(set(old) | set(new)):
            diff = new[value] - old[value]
            if diff > 0:
                added.append({"hash": value, "delta": diff})
            elif diff < 0:
                removed.append({"hash": value, "delta": diff})
        return {"added": added, "removed": removed}

    report = {
        "owned": counter_delta(before_owned, after_owned),
        "backpack": counter_delta(before_backpack, after_backpack),
        "weapon_data": counter_delta(before_weapons, after_weapons),
        "cash_before": before_root.get("Cash"),
        "cash_after": after_root.get("Cash"),
        "cash_delta": (after_root.get("Cash") or 0) - (before_root.get("Cash") or 0),
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Inspect and unpack theHunter: Call of the Wild save files.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    scan = subparsers.add_parser("scan", help="Scan all files in a save directory.")
    scan.add_argument("save_dir", nargs="?", default=str(DEFAULT_SAVE_DIR))
    scan.set_defaults(func=command_scan)

    unpack = subparsers.add_parser("unpack", help="Unpack one save file into decompressed and JSON outputs.")
    unpack.add_argument("file")
    unpack.add_argument("output_dir")
    unpack.set_defaults(func=command_unpack)

    repack = subparsers.add_parser("repack", help="Repack an edited JSON file into a new save file.")
    repack.add_argument("source_save")
    repack.add_argument("edited_json")
    repack.add_argument("output_save")
    repack.set_defaults(func=command_repack)

    repack_inplace = subparsers.add_parser("repack-inplace", help="Back up and replace the original save with data from an edited JSON file.")
    repack_inplace.add_argument("source_save")
    repack_inplace.add_argument("edited_json")
    repack_inplace.add_argument("--overwrite-backup", action="store_true")
    repack_inplace.set_defaults(func=command_repack_inplace)

    profile = subparsers.add_parser("profile-report", help="Print a focused report for thp_player_profile_adf.")
    profile.add_argument("save_dir", nargs="?", default=str(DEFAULT_SAVE_DIR))
    profile.set_defaults(func=command_profile_report)

    player_info = subparsers.add_parser("playerinfo-report", help="Print a focused report for playerinformation_adf.")
    player_info.add_argument("save_dir", nargs="?", default=str(DEFAULT_SAVE_DIR))
    player_info.set_defaults(func=command_playerinfo_report)

    compare_profiles = subparsers.add_parser("compare-profiles", help="Compare inventory-related profile data between two save directories.")
    compare_profiles.add_argument("before_save_dir")
    compare_profiles.add_argument("after_save_dir")
    compare_profiles.set_defaults(func=command_compare_profiles)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
