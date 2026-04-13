from __future__ import annotations

from dataclasses import dataclass, field
import io
import json
import struct
from pathlib import Path
from typing import Any
import zlib


PRIMITIVE_TYPES: dict[int, tuple[str, str]] = {
    0x580D0A62: ("sint08", "<b"),
    0x0CA2821D: ("uint08", "<B"),
    0xD13FCF93: ("sint16", "<h"),
    0x86D152BD: ("uint16", "<H"),
    0x192FE633: ("sint32", "<i"),
    0x075E4E4F: ("uint32", "<I"),
    0xAF41354F: ("sint64", "<q"),
    0xA139E01F: ("uint64", "<Q"),
    0x7515A207: ("float", "<f"),
    0xC609F663: ("double", "<d"),
}
STRING_TYPE = 0x8955583E
DEFERRED_TYPE = 0xDEFE88ED
METATYPE_NAMES = {
    0: "Primitive",
    1: "Structure",
    2: "Pointer",
    3: "Array",
    4: "InlineArray",
    5: "String",
    6: "MetaType6",
    7: "BitField",
    8: "Enumeration",
    9: "StringHash",
}


class AdfParseError(RuntimeError):
    pass


class Buffer:
    def __init__(self, data: bytes):
        self.data = data
        self.size = len(data)

    def ensure(self, offset: int, size: int) -> None:
        if offset < 0 or offset + size > self.size:
            raise AdfParseError(f"Out of range read at {offset} size {size} (len={self.size})")

    def unpack(self, offset: int, fmt: str) -> tuple[Any, int]:
        size = struct.calcsize(fmt)
        self.ensure(offset, size)
        values = struct.unpack_from(fmt, self.data, offset)
        if len(values) == 1:
            return values[0], offset + size
        return values, offset + size

    def read_bytes(self, offset: int, size: int) -> tuple[bytes, int]:
        self.ensure(offset, size)
        return self.data[offset:offset + size], offset + size

    def read_cstring(self, offset: int) -> tuple[str, int]:
        end = self.data.find(b"\x00", offset)
        if end < 0:
            raise AdfParseError(f"Missing string terminator at {offset}")
        return self.data[offset:end].decode("utf-8", errors="replace"), end + 1


@dataclass(slots=True)
class StringHashEntry:
    value: str
    value_hash: int


@dataclass(slots=True)
class MemberDef:
    name: str
    type_hash: int
    size: int
    offset: int
    bit_offset: int
    default_type: int
    default_value: int


@dataclass(slots=True)
class EnumDef:
    name: str
    value: int


@dataclass(slots=True)
class TypeDef:
    metatype: int
    size: int
    alignment: int
    type_hash: int
    name: str
    flags: int
    element_type_hash: int
    element_length: int
    members: list[MemberDef] = field(default_factory=list)
    enum_members: list[EnumDef] = field(default_factory=list)


@dataclass(slots=True)
class InstanceEntry:
    name_hash: int
    type_hash: int
    offset: int
    size: int
    name: str


@dataclass(slots=True)
class SaveWrapper:
    file_path: Path
    wrapper_magic: str
    wrapper_version: int
    wrapper_header: bytes
    compressed_payload: bytes
    decompressed_payload: bytes
    adf_variant: str
    adf_prefix: bytes
    adf_payload: bytes


@dataclass(slots=True)
class AdfFile:
    source_path: Path
    version: int
    instance_count: int
    instance_offset: int
    typedef_count: int
    typedef_offset: int
    stringhash_count: int
    stringhash_offset: int
    nametable_count: int
    nametable_offset: int
    total_size: int
    unknown: list[int]
    comment: str
    name_table: list[str]
    string_hashes: list[StringHashEntry]
    type_defs: dict[int, TypeDef]
    instances: list[InstanceEntry]
    values: list[dict[str, Any]]


class AdfParser:
    def __init__(self, data: bytes):
        self.buffer = Buffer(data)
        self.data = data
        self.string_hashes: dict[int, str] = {}
        self.type_defs: dict[int, TypeDef] = {}

    @staticmethod
    def unwrap_save_file(path: str | Path) -> SaveWrapper:
        file_path = Path(path)
        raw = file_path.read_bytes()
        if len(raw) < 32:
            raise AdfParseError("File too short for SAVE wrapper")
        if raw[:4] != b"SAVE":
            raise AdfParseError(f"Unsupported wrapper magic {raw[:4]!r}")
        wrapper_version = struct.unpack_from("<I", raw, 4)[0]
        compressed = raw[32:]
        decompressed = zlib.decompress(compressed)
        if decompressed.startswith(b" FDA"):
            adf_variant = "ADF"
            adf_prefix = b""
            adf_payload = decompressed
        elif len(decompressed) >= 9 and decompressed[5:9] == b" FDA":
            adf_variant = "ADF5"
            adf_prefix = decompressed[:5]
            adf_payload = decompressed[5:]
        else:
            raise AdfParseError("Decompressed payload does not contain ADF header")
        return SaveWrapper(
            file_path=file_path,
            wrapper_magic="SAVE",
            wrapper_version=wrapper_version,
            wrapper_header=raw[:32],
            compressed_payload=compressed,
            decompressed_payload=decompressed,
            adf_variant=adf_variant,
            adf_prefix=adf_prefix,
            adf_payload=adf_payload,
        )

    def parse(self, source_path: str | Path) -> AdfFile:
        magic, pos = self.buffer.read_bytes(0, 4)
        if magic != b" FDA":
            raise AdfParseError(f"Invalid ADF magic {magic!r}")

        version, pos = self.buffer.unpack(pos, "<I")
        instance_count, pos = self.buffer.unpack(pos, "<I")
        instance_offset, pos = self.buffer.unpack(pos, "<I")
        typedef_count, pos = self.buffer.unpack(pos, "<I")
        typedef_offset, pos = self.buffer.unpack(pos, "<I")
        stringhash_count, pos = self.buffer.unpack(pos, "<I")
        stringhash_offset, pos = self.buffer.unpack(pos, "<I")
        nametable_count, pos = self.buffer.unpack(pos, "<I")
        nametable_offset, pos = self.buffer.unpack(pos, "<I")
        total_size, pos = self.buffer.unpack(pos, "<I")
        unknown = list(struct.unpack_from("<IIIII", self.data, pos))
        pos += 20
        comment, _ = self.buffer.read_cstring(pos)

        name_table = self._read_name_table(nametable_count, nametable_offset)
        string_hash_entries = self._read_string_hash_table(stringhash_count, stringhash_offset)
        self.type_defs = self._read_typedefs(typedef_count, typedef_offset, name_table)
        instances = self._read_instances(instance_count, instance_offset, name_table)
        values = [self._read_instance_entry(entry) for entry in instances]

        return AdfFile(
            source_path=Path(source_path),
            version=version,
            instance_count=instance_count,
            instance_offset=instance_offset,
            typedef_count=typedef_count,
            typedef_offset=typedef_offset,
            stringhash_count=stringhash_count,
            stringhash_offset=stringhash_offset,
            nametable_count=nametable_count,
            nametable_offset=nametable_offset,
            total_size=total_size,
            unknown=unknown,
            comment=comment,
            name_table=name_table,
            string_hashes=string_hash_entries,
            type_defs=self.type_defs,
            instances=instances,
            values=values,
        )

    def _read_name_table(self, count: int, offset: int) -> list[str]:
        lengths = []
        pos = offset
        for _ in range(count):
            length, pos = self.buffer.unpack(pos, "<B")
            lengths.append(length)
        names: list[str] = []
        for length in lengths:
            raw, pos = self.buffer.read_bytes(pos, length + 1)
            names.append(raw[:-1].decode("utf-8", errors="replace"))
        return names

    def _read_string_hash_table(self, count: int, offset: int) -> list[StringHashEntry]:
        entries: list[StringHashEntry] = []
        pos = offset
        for _ in range(count):
            value, pos = self.buffer.read_cstring(pos)
            value_hash, pos = self.buffer.unpack(pos, "<Q")
            entry = StringHashEntry(value=value, value_hash=value_hash)
            entries.append(entry)
            self.string_hashes[value_hash] = value
        return entries

    def _read_typedefs(self, count: int, offset: int, name_table: list[str]) -> dict[int, TypeDef]:
        pos = offset
        result: dict[int, TypeDef] = {}
        for _ in range(count):
            metatype, pos = self.buffer.unpack(pos, "<I")
            size, pos = self.buffer.unpack(pos, "<I")
            alignment, pos = self.buffer.unpack(pos, "<I")
            type_hash, pos = self.buffer.unpack(pos, "<I")
            name_index, pos = self.buffer.unpack(pos, "<Q")
            flags, pos = self.buffer.unpack(pos, "<I")
            element_type_hash, pos = self.buffer.unpack(pos, "<I")
            element_length, pos = self.buffer.unpack(pos, "<I")
            type_def = TypeDef(
                metatype=metatype,
                size=size,
                alignment=alignment,
                type_hash=type_hash,
                name=name_table[name_index],
                flags=flags,
                element_type_hash=element_type_hash,
                element_length=element_length,
            )
            extra_count, pos = self.buffer.unpack(pos, "<I")
            if metatype == 1:
                for _ in range(extra_count):
                    member_name_index, pos = self.buffer.unpack(pos, "<Q")
                    member_type_hash, pos = self.buffer.unpack(pos, "<I")
                    member_size, pos = self.buffer.unpack(pos, "<I")
                    packed_offset, pos = self.buffer.unpack(pos, "<I")
                    default_type, pos = self.buffer.unpack(pos, "<I")
                    default_value, pos = self.buffer.unpack(pos, "<Q")
                    type_def.members.append(
                        MemberDef(
                            name=name_table[member_name_index],
                            type_hash=member_type_hash,
                            size=member_size,
                            offset=packed_offset & 0x00FFFFFF,
                            bit_offset=(packed_offset >> 24) & 0xFF,
                            default_type=default_type,
                            default_value=default_value,
                        )
                    )
            elif metatype == 8:
                for _ in range(extra_count):
                    enum_name_index, pos = self.buffer.unpack(pos, "<Q")
                    enum_value, pos = self.buffer.unpack(pos, "<I")
                    type_def.enum_members.append(EnumDef(name=name_table[enum_name_index], value=enum_value))
            result[type_hash] = type_def
        return result

    def _read_instances(self, count: int, offset: int, name_table: list[str]) -> list[InstanceEntry]:
        pos = offset
        instances: list[InstanceEntry] = []
        for _ in range(count):
            name_hash, pos = self.buffer.unpack(pos, "<I")
            type_hash, pos = self.buffer.unpack(pos, "<I")
            data_offset, pos = self.buffer.unpack(pos, "<I")
            size, pos = self.buffer.unpack(pos, "<I")
            name_index, pos = self.buffer.unpack(pos, "<Q")
            instances.append(
                InstanceEntry(
                    name_hash=name_hash,
                    type_hash=type_hash,
                    offset=data_offset,
                    size=size,
                    name=name_table[name_index],
                )
            )
        return instances

    def _read_instance_entry(self, entry: InstanceEntry) -> dict[str, Any]:
        value, _ = self._read_value(entry.offset, entry.type_hash, entry.offset)
        return {
            "instance_name": entry.name,
            "name_hash": f"0x{entry.name_hash:08X}",
            "type_hash": f"0x{entry.type_hash:08X}",
            "offset": entry.offset,
            "size": entry.size,
            "value": self._convert_value(value),
        }

    def _read_value(self, pos: int, type_hash: int, abs_offset: int, bit_offset: int | None = None) -> tuple[Any, int]:
        if type_hash in PRIMITIVE_TYPES:
            _, fmt = PRIMITIVE_TYPES[type_hash]
            return self.buffer.unpack(pos, fmt)

        if type_hash == STRING_TYPE:
            str_offset, pos = self.buffer.unpack(pos, "<I")
            _length, pos = self.buffer.unpack(pos, "<I")
            if str_offset == 0:
                return "", pos
            text, _ = self.buffer.read_cstring(str_offset)
            return text, pos

        if type_hash == DEFERRED_TYPE:
            value_offset, pos = self.buffer.unpack(pos, "<I")
            _unknown, pos = self.buffer.unpack(pos, "<I")
            sub_type_hash, pos = self.buffer.unpack(pos, "<I")
            _unknown2, pos = self.buffer.unpack(pos, "<I")
            if value_offset == 0 or sub_type_hash == 0:
                return None, pos
            value, _ = self._read_value(value_offset, sub_type_hash, abs_offset)
            return value, pos

        type_def = self.type_defs.get(type_hash)
        if type_def is None:
            raw, pos2 = self.buffer.read_bytes(pos, 8)
            return {"__unknown_type__": f"0x{type_hash:08X}", "raw": raw.hex()}, pos2

        if type_def.metatype == 1:
            base = pos
            obj: dict[str, Any] = {}
            for member in type_def.members:
                try:
                    member_value, _ = self._read_value(base + member.offset, member.type_hash, abs_offset, member.bit_offset)
                    obj[member.name] = member_value
                except Exception as exc:
                    obj[member.name] = {
                        "__parse_error__": str(exc),
                        "type_hash": f"0x{member.type_hash:08X}",
                        "offset": base + member.offset,
                    }
            return obj, base + type_def.size

        if type_def.metatype == 2:
            pointer_value, pos = self.buffer.unpack(pos, "<Q")
            return {
                "__pointer__": pointer_value,
                "__target_type__": f"0x{type_def.element_type_hash:08X}",
            }, pos

        if type_def.metatype in {3, 4}:
            if type_def.metatype == 3:
                array_offset, pos = self.buffer.unpack(pos, "<I")
                _flags, pos = self.buffer.unpack(pos, "<I")
                length, pos = self.buffer.unpack(pos, "<I")
                if array_offset == 0 and length == 0:
                    return [], pos
                values, _ = self._read_array(array_offset, length, type_def.element_type_hash, abs_offset)
                return values, pos
            values, end = self._read_array(pos, type_def.element_length, type_def.element_type_hash, abs_offset)
            return values, end

        if type_def.metatype == 7:
            if type_def.size == 1:
                raw_value, pos = self.buffer.unpack(pos, "<B")
            elif type_def.size == 2:
                raw_value, pos = self.buffer.unpack(pos, "<H")
            elif type_def.size == 4:
                raw_value, pos = self.buffer.unpack(pos, "<I")
            elif type_def.size == 8:
                raw_value, pos = self.buffer.unpack(pos, "<Q")
            else:
                raise AdfParseError(f"Unsupported bitfield size {type_def.size}")
            if bit_offset is None:
                bit_offset = 0
            return bool((raw_value >> bit_offset) & 1), pos

        if type_def.metatype == 8:
            raw_value, pos = self.buffer.unpack(pos, "<I")
            enum_name = None
            for member in type_def.enum_members:
                if member.value == raw_value:
                    enum_name = member.name
                    break
            return {"value": raw_value, "name": enum_name}, pos

        if type_def.metatype == 9:
            if type_def.size == 4:
                raw_value, pos = self.buffer.unpack(pos, "<I")
            elif type_def.size == 6:
                p1, pos = self.buffer.unpack(pos, "<H")
                p2, pos = self.buffer.unpack(pos, "<H")
                p3, pos = self.buffer.unpack(pos, "<H")
                raw_value = (p1 << 32) | (p2 << 16) | p3
            elif type_def.size == 8:
                raw_value, pos = self.buffer.unpack(pos, "<Q")
            else:
                raw_bytes, pos = self.buffer.read_bytes(pos, type_def.size)
                raw_value = int.from_bytes(raw_bytes, "little")
            return {
                "hash": raw_value,
                "hash_hex": f"0x{raw_value:0{type_def.size * 2}X}",
                "text": self.string_hashes.get(raw_value),
            }, pos

        raw_bytes, pos = self.buffer.read_bytes(pos, max(1, type_def.size))
        return {
            "__metatype__": type_def.metatype,
            "__metatype_name__": METATYPE_NAMES.get(type_def.metatype, str(type_def.metatype)),
            "raw": raw_bytes.hex(),
        }, pos

    def _read_array(self, start: int, length: int, element_type_hash: int, abs_offset: int) -> tuple[list[Any], int]:
        values: list[Any] = []
        pos = start
        if element_type_hash in PRIMITIVE_TYPES:
            _, fmt = PRIMITIVE_TYPES[element_type_hash]
            size = struct.calcsize(fmt)
            for _ in range(length):
                try:
                    value, pos = self.buffer.unpack(pos, fmt)
                    values.append(value)
                except Exception as exc:
                    values.append({"__parse_error__": str(exc), "offset": pos})
                    break
            return values, start + length * size
        for _ in range(length):
            try:
                value, pos = self._read_value(pos, element_type_hash, abs_offset)
                values.append(value)
            except Exception as exc:
                values.append({"__parse_error__": str(exc), "offset": pos})
                break
        return values, pos

    def _convert_value(self, value: Any) -> Any:
        if isinstance(value, dict):
            return {k: self._convert_value(v) for k, v in value.items()}
        if isinstance(value, list):
            return [self._convert_value(v) for v in value]
        if isinstance(value, bytes):
            return value.hex()
        return value

    def patch_from_json_payload(self, payload: dict[str, Any]) -> bytes:
        if "instances" not in payload or not isinstance(payload["instances"], list):
            raise AdfParseError("Edited JSON must contain an 'instances' list")

        edited_instances = payload["instances"]
        current_adf = self.parse("<current>")
        if len(edited_instances) != len(current_adf.instances):
            raise AdfParseError("Edited JSON instance count does not match the save file")

        out = bytearray(self.data)
        for entry, current_instance, edited in zip(current_adf.instances, current_adf.values, edited_instances):
            if not isinstance(edited, dict):
                raise AdfParseError("Each edited instance must be an object")
            edited_value = edited.get("value")
            current_value = current_instance.get("value")
            self._patch_value(out, entry.offset, entry.type_hash, current_value, edited_value, entry.offset)
        return bytes(out)

    def _read_instances_from_current_state(self) -> list[InstanceEntry]:
        magic, pos = self.buffer.read_bytes(0, 4)
        if magic != b" FDA":
            raise AdfParseError(f"Invalid ADF magic {magic!r}")
        _version, pos = self.buffer.unpack(pos, "<I")
        instance_count, pos = self.buffer.unpack(pos, "<I")
        instance_offset, pos = self.buffer.unpack(pos, "<I")
        _typedef_count, pos = self.buffer.unpack(pos, "<I")
        _typedef_offset, pos = self.buffer.unpack(pos, "<I")
        _stringhash_count, pos = self.buffer.unpack(pos, "<I")
        _stringhash_offset, pos = self.buffer.unpack(pos, "<I")
        nametable_count, pos = self.buffer.unpack(pos, "<I")
        nametable_offset, pos = self.buffer.unpack(pos, "<I")
        name_table = self._read_name_table(nametable_count, nametable_offset)
        return self._read_instances(instance_count, instance_offset, name_table)

    def _patch_value(
        self,
        out: bytearray,
        pos: int,
        type_hash: int,
        current_value: Any,
        edited_value: Any,
        abs_offset: int,
        bit_offset: int | None = None,
    ) -> int:
        if edited_value == current_value:
            return self._advance_position(pos, type_hash, abs_offset)

        type_def = self.type_defs.get(type_hash)
        if type_def is not None and type_def.metatype == 1 and isinstance(current_value, dict) and isinstance(edited_value, dict):
            base = pos
            for member in type_def.members:
                if member.name not in edited_value:
                    continue
                cur_member = current_value.get(member.name)
                new_member = edited_value.get(member.name)
                if cur_member == new_member:
                    continue
                self._patch_value(out, base + member.offset, member.type_hash, cur_member, new_member, abs_offset, member.bit_offset)
            return base + type_def.size

        if type_def is not None and type_def.metatype in {3, 4} and isinstance(edited_value, list):
            if type_def.metatype == 3:
                array_offset = struct.unpack_from("<I", out, pos)[0]
                stored_length = struct.unpack_from("<I", out, pos + 8)[0]
                current_list = current_value if isinstance(current_value, list) else []
                self._patch_array_values(
                    out,
                    array_offset,
                    stored_length,
                    type_def.element_type_hash,
                    current_list,
                    edited_value,
                    abs_offset,
                )
                return pos + 12
            current_list = current_value if isinstance(current_value, list) else []
            self._patch_array_values(
                out,
                pos,
                type_def.element_length,
                type_def.element_type_hash,
                current_list,
                edited_value,
                abs_offset,
            )
            return pos + type_def.size

        self._write_value(out, pos, type_hash, edited_value, abs_offset, bit_offset)
        return self._advance_position(pos, type_hash, abs_offset)

    def _patch_array_values(
        self,
        out: bytearray,
        start: int,
        stored_length: int,
        element_type_hash: int,
        current_values: list[Any],
        edited_values: list[Any],
        abs_offset: int,
    ) -> int:
        if len(edited_values) > stored_length:
            raise AdfParseError(f"Edited array is longer than stored length {stored_length}")
        pos = start
        for index in range(stored_length):
            current_item = current_values[index] if index < len(current_values) else None
            if index < len(edited_values):
                edited_item = edited_values[index]
                if edited_item != current_item:
                    pos = self._patch_value(out, pos, element_type_hash, current_item, edited_item, abs_offset)
                    continue
            pos = self._advance_position(pos, element_type_hash, abs_offset)
        return pos

    def _advance_position(self, pos: int, type_hash: int, abs_offset: int) -> int:
        _, new_pos = self._read_value(pos, type_hash, abs_offset)
        return new_pos

    def _write_value(
        self,
        out: bytearray,
        pos: int,
        type_hash: int,
        value: Any,
        abs_offset: int,
        bit_offset: int | None = None,
    ) -> int:
        if isinstance(value, dict) and "__parse_error__" in value:
            return pos

        if type_hash in PRIMITIVE_TYPES:
            _, fmt = PRIMITIVE_TYPES[type_hash]
            struct.pack_into(fmt, out, pos, value)
            return pos + struct.calcsize(fmt)

        if type_hash == STRING_TYPE:
            string_offset = struct.unpack_from("<I", out, pos)[0]
            original_length = struct.unpack_from("<I", out, pos + 4)[0]
            text = "" if value is None else str(value)
            encoded = text.encode("utf-8")
            if len(encoded) > original_length:
                raise AdfParseError(
                    f"String too long at {pos}: {len(encoded)} > original capacity {original_length}"
                )
            struct.pack_into("<I", out, pos + 4, len(encoded))
            out[string_offset:string_offset + original_length + 1] = b"\x00" * (original_length + 1)
            out[string_offset:string_offset + len(encoded)] = encoded
            return pos + 8

        if type_hash == DEFERRED_TYPE:
            value_offset = struct.unpack_from("<I", out, pos)[0]
            sub_type_hash = struct.unpack_from("<I", out, pos + 8)[0]
            if value_offset != 0 and sub_type_hash != 0 and value is not None:
                self._write_value(out, value_offset, sub_type_hash, value, abs_offset)
            return pos + 16

        type_def = self.type_defs.get(type_hash)
        if type_def is None:
            if isinstance(value, dict) and "raw" in value:
                raw = bytes.fromhex(value["raw"])
                out[pos:pos + len(raw)] = raw
                return pos + len(raw)
            raise AdfParseError(f"Unsupported unknown type 0x{type_hash:08X}")

        if type_def.metatype == 1:
            if not isinstance(value, dict):
                raise AdfParseError(f"Structure 0x{type_hash:08X} expects an object")
            base = pos
            for member in type_def.members:
                if member.name not in value:
                    continue
                self._write_value(out, base + member.offset, member.type_hash, value[member.name], abs_offset, member.bit_offset)
            return base + type_def.size

        if type_def.metatype == 2:
            pointer_value = value
            if isinstance(value, dict):
                pointer_value = value.get("__pointer__", struct.unpack_from("<Q", out, pos)[0])
            struct.pack_into("<Q", out, pos, int(pointer_value))
            return pos + 8

        if type_def.metatype in {3, 4}:
            if not isinstance(value, list):
                raise AdfParseError(f"Array 0x{type_hash:08X} expects a list")
            if type_def.metatype == 3:
                array_offset = struct.unpack_from("<I", out, pos)[0]
                stored_length = struct.unpack_from("<I", out, pos + 8)[0]
                if len(value) > stored_length:
                    raise AdfParseError(
                        f"Array 0x{type_hash:08X} has length {stored_length}, edited JSON has {len(value)}"
                    )
                self._write_array_values(out, array_offset, stored_length, type_def.element_type_hash, value, abs_offset)
                return pos + 12
            if len(value) > type_def.element_length:
                raise AdfParseError(
                    f"Inline array 0x{type_hash:08X} has length {type_def.element_length}, edited JSON has {len(value)}"
                )
            self._write_array_values(out, pos, type_def.element_length, type_def.element_type_hash, value, abs_offset)
            return pos + type_def.size

        if type_def.metatype == 7:
            if type_def.size == 1:
                fmt = "<B"
            elif type_def.size == 2:
                fmt = "<H"
            elif type_def.size == 4:
                fmt = "<I"
            elif type_def.size == 8:
                fmt = "<Q"
            else:
                raise AdfParseError(f"Unsupported bitfield size {type_def.size}")
            raw_value = struct.unpack_from(fmt, out, pos)[0]
            actual_bit = 0 if bit_offset is None else bit_offset
            if bool(value):
                raw_value |= 1 << actual_bit
            else:
                raw_value &= ~(1 << actual_bit)
            struct.pack_into(fmt, out, pos, raw_value)
            return pos + struct.calcsize(fmt)

        if type_def.metatype == 8:
            raw_value = self._coerce_enum_value(type_def, value)
            struct.pack_into("<I", out, pos, raw_value)
            return pos + 4

        if type_def.metatype == 9:
            raw_value = self._coerce_hash_value(value)
            if type_def.size == 4:
                struct.pack_into("<I", out, pos, raw_value & 0xFFFFFFFF)
                return pos + 4
            if type_def.size == 6:
                struct.pack_into("<HHH", out, pos, (raw_value >> 32) & 0xFFFF, (raw_value >> 16) & 0xFFFF, raw_value & 0xFFFF)
                return pos + 6
            if type_def.size == 8:
                struct.pack_into("<Q", out, pos, raw_value)
                return pos + 8
            out[pos:pos + type_def.size] = int(raw_value).to_bytes(type_def.size, "little", signed=False)
            return pos + type_def.size

        if isinstance(value, dict) and "raw" in value:
            raw = bytes.fromhex(value["raw"])
            out[pos:pos + len(raw)] = raw
            return pos + len(raw)
        raise AdfParseError(f"Unsupported metatype {type_def.metatype} for 0x{type_hash:08X}")

    def _write_array_values(
        self,
        out: bytearray,
        start: int,
        stored_length: int,
        element_type_hash: int,
        edited_values: list[Any],
        abs_offset: int,
    ) -> int:
        pos = start
        if element_type_hash in PRIMITIVE_TYPES:
            _, fmt = PRIMITIVE_TYPES[element_type_hash]
            size = struct.calcsize(fmt)
            for item in edited_values:
                if isinstance(item, dict) and "__parse_error__" in item:
                    pos += size
                    continue
                struct.pack_into(fmt, out, pos, item)
                pos += size
            return start + stored_length * size

        for item in edited_values:
            pos = self._write_value(out, pos, element_type_hash, item, abs_offset)
        return pos

    def _coerce_enum_value(self, type_def: TypeDef, value: Any) -> int:
        if isinstance(value, int):
            return value
        if isinstance(value, str):
            for member in type_def.enum_members:
                if member.name == value:
                    return member.value
            raise AdfParseError(f"Unknown enum member '{value}' for {type_def.name}")
        if isinstance(value, dict):
            if isinstance(value.get("value"), int):
                return value["value"]
            if isinstance(value.get("name"), str):
                return self._coerce_enum_value(type_def, value["name"])
        raise AdfParseError(f"Cannot coerce enum value for {type_def.name}: {value!r}")

    def _coerce_hash_value(self, value: Any) -> int:
        if isinstance(value, int):
            return value
        if isinstance(value, str):
            return int(value, 0)
        if isinstance(value, dict):
            if isinstance(value.get("hash"), int):
                return value["hash"]
            if isinstance(value.get("hash_hex"), str):
                return int(value["hash_hex"], 0)
        raise AdfParseError(f"Cannot coerce hash value: {value!r}")


def dump_adf_to_json(adf_file: AdfFile) -> str:
    payload = {
        "source_path": str(adf_file.source_path),
        "version": adf_file.version,
        "instance_count": adf_file.instance_count,
        "typedef_count": adf_file.typedef_count,
        "stringhash_count": adf_file.stringhash_count,
        "nametable_count": adf_file.nametable_count,
        "total_size": adf_file.total_size,
        "comment": adf_file.comment,
        "instances": adf_file.values,
    }
    return json.dumps(payload, indent=2, ensure_ascii=False)


def load_and_parse_save(path: str | Path) -> tuple[SaveWrapper, AdfFile]:
    wrapper = AdfParser.unwrap_save_file(path)
    parser = AdfParser(wrapper.adf_payload)
    adf = parser.parse(path)
    return wrapper, adf


def repack_save_from_json(source_save_path: str | Path, edited_json_path: str | Path, output_save_path: str | Path) -> Path:
    source_save_path = Path(source_save_path)
    edited_json_path = Path(edited_json_path)
    output_save_path = Path(output_save_path)

    wrapper = AdfParser.unwrap_save_file(source_save_path)
    parser = AdfParser(wrapper.adf_payload)
    parser.parse(source_save_path)

    payload = json.loads(edited_json_path.read_text(encoding="utf-8"))
    patched_adf = parser.patch_from_json_payload(payload)
    patched_decompressed = wrapper.adf_prefix + patched_adf

    header = bytearray(wrapper.wrapper_header)
    struct.pack_into("<I", header, 8, len(patched_decompressed))
    struct.pack_into("<I", header, 24, len(patched_decompressed))

    compressed = zlib.compress(patched_decompressed)
    output_save_path.parent.mkdir(parents=True, exist_ok=True)
    output_save_path.write_bytes(bytes(header) + compressed)
    return output_save_path
