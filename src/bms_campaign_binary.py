"""Minimal, self-contained Falcon BMS 4.38 campaign binary support.

This module deliberately implements only the structures required by Campaign
Restorer.  It treats every unrelated embedded campaign section as opaque bytes.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import struct
import xml.etree.ElementTree as ET


class BinaryFormatError(RuntimeError):
    pass


def _u16(data: bytes | bytearray, offset: int) -> int:
    return struct.unpack_from("<H", data, offset)[0]


def _i16(data: bytes | bytearray, offset: int) -> int:
    return struct.unpack_from("<h", data, offset)[0]


def _u32(data: bytes | bytearray, offset: int) -> int:
    return struct.unpack_from("<I", data, offset)[0]


def _i32(data: bytes | bytearray, offset: int) -> int:
    return struct.unpack_from("<i", data, offset)[0]


class Cursor:
    def __init__(self, data: bytes | bytearray):
        self.data = data
        self.pos = 0

    def take(self, count: int) -> int:
        if count < 0 or self.pos + count > len(self.data):
            raise BinaryFormatError(f"Unexpected end of data at offset {self.pos}.")
        start = self.pos
        self.pos += count
        return start

    def u8(self) -> int:
        return self.data[self.take(1)]

    def u16(self) -> int:
        return _u16(self.data, self.take(2))

    def i16(self) -> int:
        return _i16(self.data, self.take(2))

    def u32(self) -> int:
        return _u32(self.data, self.take(4))

    def i32(self) -> int:
        return _i32(self.data, self.take(4))

    def skip(self, count: int) -> None:
        self.take(count)


def lzss_expand(payload: bytes, output_size: int) -> bytes:
    """Expand the 12/4-bit LZSS stream used by Falcon campaign files."""
    if output_size == 0:
        return b""
    window = bytearray(4096)
    output = bytearray()
    source = 0
    window_pos = 1
    while len(output) < output_size:
        if source >= len(payload):
            raise BinaryFormatError("Truncated LZSS flag byte.")
        flags = payload[source]
        source += 1
        for bit in range(8):
            if len(output) >= output_size:
                break
            if flags & (1 << bit):
                if source >= len(payload):
                    raise BinaryFormatError("Truncated LZSS literal.")
                value = payload[source]
                source += 1
                output.append(value)
                window[window_pos] = value
                window_pos = (window_pos + 1) & 0xFFF
            else:
                if source + 2 > len(payload):
                    raise BinaryFormatError("Truncated LZSS match.")
                first, second = payload[source], payload[source + 1]
                source += 2
                match_pos = ((first & 0x0F) << 8) | second
                match_len = (first >> 4) + 2
                for index in range(match_len):
                    if len(output) >= output_size:
                        break
                    value = window[(match_pos + index) & 0xFFF]
                    output.append(value)
                    window[window_pos] = value
                    window_pos = (window_pos + 1) & 0xFFF
    return bytes(output)


def lzss_literals(data: bytes) -> bytes:
    """Create a valid LZSS stream using literal tokens only."""
    output = bytearray()
    for offset in range(0, len(data), 8):
        chunk = data[offset : offset + 8]
        output.append((1 << len(chunk)) - 1)
        output.extend(chunk)
    return bytes(output)


@dataclass
class CamEntry:
    name: str
    raw: bytes
    decoded: bytes | None = None
    record_count: int | None = None
    trailing: bytes = b""


class CamFile:
    def __init__(self, blob: bytes):
        if len(blob) < 8:
            raise BinaryFormatError("Campaign file is too small.")
        directory = _u32(blob, 0)
        if directory + 4 > len(blob):
            raise BinaryFormatError("Campaign directory points outside the file.")
        cursor = Cursor(blob)
        cursor.pos = directory
        count = cursor.u32()
        self.entries: list[CamEntry] = []
        for _ in range(count):
            name_len = cursor.u8()
            name_start = cursor.take(name_len)
            try:
                name = blob[name_start : name_start + name_len].decode("ascii")
            except UnicodeDecodeError as exc:
                raise BinaryFormatError("Campaign entry name is not ASCII.") from exc
            offset, length = cursor.u32(), cursor.u32()
            if offset + length > len(blob):
                raise BinaryFormatError(f"Campaign entry {name!r} is out of bounds.")
            raw = blob[offset : offset + length]
            if name.lower().endswith(".uni"):
                if len(raw) < 10:
                    raise BinaryFormatError(f"Campaign entry {name!r} is truncated.")
                compressed_size, records, unpacked = struct.unpack_from("<IHI", raw)
                packed_end = compressed_size + 4
                if packed_end > len(raw) or any(raw[packed_end:]):
                    raise BinaryFormatError(f"Campaign entry {name!r} has an invalid size.")
                decoded = lzss_expand(raw[10:packed_end], unpacked)
                self.entries.append(CamEntry(name, raw, decoded, records, raw[packed_end:]))
            else:
                self.entries.append(CamEntry(name, raw))

    def one(self, suffix: str) -> CamEntry:
        matches = [item for item in self.entries if item.name.lower().endswith(suffix)]
        if len(matches) != 1:
            raise BinaryFormatError(f"Expected one embedded {suffix} entry; found {len(matches)}.")
        return matches[0]

    def named(self, name: str) -> CamEntry:
        matches = [item for item in self.entries if item.name == name]
        if len(matches) != 1:
            raise BinaryFormatError(f"Expected one embedded entry named {name!r}.")
        return matches[0]

    def version(self) -> int:
        try:
            return int(self.one(".ver").raw.decode("ascii").strip("\x00\r\n "))
        except (UnicodeDecodeError, ValueError) as exc:
            raise BinaryFormatError("Embedded .ver entry is not numeric.") from exc

    def rebuild(self, modified_uni: bytes) -> bytes:
        uni = self.one(".uni")
        packed = lzss_literals(modified_uni)
        new_uni = (
            struct.pack("<IHI", len(packed) + 6, uni.record_count, len(modified_uni))
            + packed + uni.trailing
        )
        output = bytearray(b"\0\0\0\0")
        directory_rows: list[tuple[str, int, int]] = []
        for entry in self.entries:
            raw = new_uni if entry is uni else entry.raw
            directory_rows.append((entry.name, len(output), len(raw)))
            output.extend(raw)
        directory_offset = len(output)
        output.extend(struct.pack("<I", len(directory_rows)))
        for name, offset, length in directory_rows:
            encoded = name.encode("ascii")
            if len(encoded) > 255:
                raise BinaryFormatError("Campaign entry name is too long.")
            output.append(len(encoded))
            output.extend(encoded)
            output.extend(struct.pack("<II", offset, length))
        struct.pack_into("<I", output, 0, directory_offset)
        return bytes(output)


@dataclass(frozen=True)
class ClassEntry:
    domain: int
    type_: int
    entity_index: int


@dataclass(frozen=True)
class UnitClass:
    name: str
    element_counts: tuple[int, ...]
    stores_index: int


class TheaterCatalog:
    def __init__(self, data_folder: Path):
        objects = data_folder / "TerrData" / "Objects"
        try:
            ct_root = ET.parse(objects / "Falcon4_CT.xml").getroot()
            ucd_root = ET.parse(objects / "Falcon4_UCD.xml").getroot()
            ssd_root = ET.parse(objects / "Falcon4_SSD.xml").getroot()
        except (OSError, ET.ParseError) as exc:
            raise BinaryFormatError(f"Could not read theater object data: {exc}") from exc

        self.classes: dict[int, ClassEntry] = {}
        for node in ct_root:
            number = int(node.attrib["Num"])
            self.classes[number] = ClassEntry(
                int(node.findtext("Domain", "0")),
                int(node.findtext("Type", "0")),
                int(node.findtext("EntityIdx", "0")),
            )

        self.unit_classes: dict[int, UnitClass] = {}
        for node in ucd_root:
            number = int(node.attrib["Num"])
            self.unit_classes[number] = UnitClass(
                (node.findtext("Name", "") or "").strip(),
                tuple(int(node.findtext(f"ElementCount_{index}", "0")) for index in range(16)),
                int(node.findtext("SquadronStoresIdx", "0")),
            )

        self.stores: dict[int, bytes] = {}
        for node in ssd_root:
            values = bytearray(1000)
            for child in node:
                if child.tag.startswith("WpnStores_"):
                    index = int(child.tag.rsplit("_", 1)[1])
                    quantity = int(child.text or "0")
                    if not (0 <= index < 1000 and 0 <= quantity <= 255):
                        raise BinaryFormatError("Theater SSD contains an invalid store value.")
                    values[index] = quantity
            self.stores[int(node.attrib["Num"])] = bytes(values)


@dataclass
class UnitView:
    index: int
    start: int
    end: int
    kind: str
    ct_index: int
    owner: int
    campaign_id: int
    flags: int
    roster_offset: int
    stores_offset: int | None = None
    pilot_status_offsets: tuple[int, ...] = ()
    supply_offset: int | None = None
    unit_class_number: int | None = None
    unit_class_name: str = ""
    element_counts: tuple[int, ...] = ()
    stores_index: int | None = None

    @property
    def human(self) -> bool:
        return bool(self.flags & 0x80)


def _waypoint(cursor: Cursor) -> None:
    haves = cursor.u8()
    cursor.skip(2 + 2 + 2 + 4 + 1 + 1 + 1 + 4)
    if haves & 2:
        cursor.skip(45)
    if haves & 1:
        cursor.skip(4)


def _prefix(cursor: Cursor, unit_type: int) -> tuple[int, int, int, int, int]:
    cursor.skip(8)
    type_copy = cursor.i16()
    if type_copy != unit_type:
        raise BinaryFormatError(
            f"Unit type copy mismatch at offset {cursor.pos - 2}: "
            f"{type_copy} != {unit_type}."
        )
    cursor.skip(2 + 2 + 4 + 4 + 2 + 2)
    owner = cursor.u8()
    campaign_id = cursor.i16()
    cursor.skip(4)
    roster_offset = cursor.take(4)
    flags = cursor.i32()
    cursor.skip(2 + 2 + 8 + 8 + 1 + 1 + 1 + 2 + 2 + 2)
    waypoint_count = cursor.u16()
    if waypoint_count > 4096:
        raise BinaryFormatError(f"Implausible waypoint count {waypoint_count}.")
    for _ in range(waypoint_count):
        _waypoint(cursor)
    return owner, campaign_id, roster_offset, flags, waypoint_count


_KNOWN_KINDS = {
    (2, 1): "flight", (2, 2): "package", (2, 3): "squadron",
    (3, 1): "battalion", (3, 2): "brigade", (4, 1): "task_force",
}


def _known_unit_at(
    data: bytes, offset: int, index: int, catalog: TheaterCatalog
) -> UnitView:
    cursor = Cursor(data)
    cursor.pos = offset
    start = offset
    unit_type = cursor.i16()
    ct_index = unit_type - 100
    class_entry = catalog.classes.get(ct_index)
    if class_entry is None:
        raise BinaryFormatError(f"Unit {index} references unknown CT {ct_index}.")
    kind = _KNOWN_KINDS.get((class_entry.domain, class_entry.type_))
    if kind is None:
        raise BinaryFormatError(
            f"Unit {index} at offset {start} has unsupported class "
            f"{class_entry.domain}/{class_entry.type_}."
        )
    owner, campaign_id, roster_offset, flags, _ = _prefix(cursor, unit_type)
    stores_offset = None
    pilot_offsets: tuple[int, ...] = ()
    supply_offset = None

    if kind == "flight":
        cursor.skip(8 + 16 + 8 + 8 + 4 + 4 + 2)
        loadouts = cursor.u8()
        cursor.skip(loadouts * 48 + 7 + 24 + 16 + 3 + 4 + 16 + 8 + 4)
    elif kind == "package":
        elements = cursor.u8()
        cursor.skip(elements * 8 + 8 + 32)
        wait_cycles = cursor.u8()
        if (flags & 0x00100000) and wait_cycles == 0:
            cursor.skip(31)
        else:
            cursor.skip(3 + 16 + 12 + 6)
            ingress = cursor.u8()
            for _ in range(ingress):
                _waypoint(cursor)
            egress = cursor.u8()
            for _ in range(egress):
                _waypoint(cursor)
            cursor.skip(76)
    elif kind == "squadron":
        cursor.skip(4 + 1 + 16)
        stores_offset = cursor.take(1000)
        statuses = []
        for _ in range(48):
            pilot_start = cursor.take(10)
            statuses.append(pilot_start + 3)
        pilot_offsets = tuple(statuses)
        cursor.skip(64 + 8 + 8 + 16 + 12 + 2 + 2 + 9)
    elif kind == "battalion":
        cursor.skip(1 + 2 + 8 + 4 + 4 + 8 + 8)
        supply_offset = cursor.take(1)
        cursor.skip(5)
    elif kind == "brigade":
        cursor.skip(1 + 2 + 8)
        elements = cursor.u8()
        cursor.skip(elements * 8)
    elif kind == "task_force":
        cursor.skip(2)

    unit_class = catalog.unit_classes.get(class_entry.entity_index)
    return UnitView(
        index=index, start=start, end=cursor.pos, kind=kind, ct_index=ct_index,
        owner=owner, campaign_id=campaign_id, flags=flags,
        roster_offset=roster_offset, stores_offset=stores_offset,
        pilot_status_offsets=pilot_offsets, supply_offset=supply_offset,
        unit_class_number=class_entry.entity_index,
        unit_class_name=unit_class.name if unit_class else "",
        element_counts=unit_class.element_counts if unit_class else (),
        stores_index=unit_class.stores_index if unit_class else None,
    )


def parse_units(data: bytes, record_count: int, catalog: TheaterCatalog) -> list[UnitView]:
    """Walk UNI records, preserving unneeded summary records as opaque spans.

    Some saves contain division/summary records outside the regular Unit
    layouts. Their boundaries are recovered conservatively from consecutive
    fully validated regular records; opaque bytes are never edited.
    """
    def class_at(offset: int):
        if offset + 2 > len(data):
            return None
        unit_type = _i16(data, offset)
        return catalog.classes.get(unit_type - 100)

    def known_run(offset: int, index: int, wanted: int = 3) -> bool:
        """Require several consecutive regular records at a candidate boundary."""
        for step in range(wanted):
            entry = class_at(offset)
            if entry is None or (entry.domain, entry.type_) not in _KNOWN_KINDS:
                return False
            try:
                unit = _known_unit_at(data, offset, index + step, catalog)
            except (BinaryFormatError, struct.error):
                return False
            offset = unit.end
        return True

    units: list[UnitView] = []
    offset = 0
    for index in range(record_count):
        if offset + 2 > len(data):
            break
        entry = class_at(offset)
        if entry is not None and (entry.domain, entry.type_) in _KNOWN_KINDS:
            try:
                parsed = _known_unit_at(data, offset, index, catalog)
            except (BinaryFormatError, struct.error):
                parsed = None
            if parsed is not None:
                units.append(parsed)
                offset = parsed.end
                continue
        boundary = None
        for candidate in range(offset + 2, min(len(data), offset + 65536)):
            if known_run(candidate, index + 1):
                boundary = candidate
                break
        if boundary is None:
            break
        units.append(UnitView(
            index=index, start=offset, end=boundary, kind="opaque",
            ct_index=_i16(data, offset) - 100, owner=-1,
            campaign_id=-1, flags=0, roster_offset=-1,
            unit_class_number=entry.entity_index if entry else None,
            unit_class_name=("Division" if entry and (entry.domain, entry.type_) == (3, 3)
                             else "Unknown record"),
        ))
        offset = boundary

    if len(units) != record_count or offset != len(data):
        raise BinaryFormatError(
            f"Unit walk parsed {len(units)}/{record_count} records and ended at "
            f"{offset}/{len(data)} bytes."
        )
    return units


@dataclass(frozen=True)
class TeamInfo:
    who: int
    coalition: int
    members: tuple[int, ...]
    stances: tuple[int, ...]


def parse_teams(tea: bytes, version: int) -> tuple[TeamInfo, ...]:
    """Parse the team relationships needed for coalition-side selection."""
    if version < 63:
        raise BinaryFormatError("Side selection requires a BMS 4.38 campaign save.")
    cursor = Cursor(tea)
    team_count = cursor.i16()
    if not 0 <= team_count <= 8:
        raise BinaryFormatError(f"Invalid team count {team_count}.")
    rows: list[TeamInfo] = []
    for _ in range(team_count):
        team_start = cursor.pos
        cursor.skip(8 + 2)
        who = cursor.u8()
        coalition = cursor.u8()
        cursor.skip(2)
        members = tuple(cursor.u8() for _ in range(8))
        stances = tuple(cursor.i16() for _ in range(8))
        cursor.pos = team_start + 748

        cursor.skip(8 + 2 + 2 + 1 + 2 + 2 + 2 + 1)
        airbases = cursor.u8()
        cursor.skip(airbases * 40 + 1)
        requests = cursor.i16()
        if requests < 0:
            raise BinaryFormatError("Negative mission-request count in .tea entry.")
        cursor.skip(requests * 76)
        cursor.skip(15 + 15)
        rows.append(TeamInfo(who, coalition, members, stances))
    if cursor.pos != len(tea):
        raise BinaryFormatError(f"Team walk ended at {cursor.pos}; .tea contains {len(tea)} bytes.")
    return tuple(rows)


def parse_team_names(cmp_raw: bytes, version: int) -> tuple[str, ...]:
    """Read the eight campaign team display names from the compressed .cmp entry."""
    if version < 52 or len(cmp_raw) < 8:
        raise BinaryFormatError("Campaign team names are unavailable in this save.")
    compressed_size = _u32(cmp_raw, 0)
    uncompressed_size = _u32(cmp_raw, 4)
    packed_end = compressed_size + 4
    if packed_end > len(cmp_raw) or compressed_size < 4 or any(cmp_raw[packed_end:]):
        raise BinaryFormatError("Embedded .cmp entry has an invalid compressed size.")
    decoded = lzss_expand(cmp_raw[8 : 8 + compressed_size - 4], uncompressed_size)

    # BMS 4.38 and 4.38 U2 campaign versions 109/110 place the fixed eight TeamBasicInfo rows
    # after 128 bytes of campaign and Tactical Engagement header fields. Each
    # row contains flag/color bytes, a 20-byte name, and a 200-byte motto.
    cursor = Cursor(decoded)
    cursor.skip(128)
    names: list[str] = []
    for _ in range(8):
        cursor.skip(2)
        name_start = cursor.take(20)
        raw_name = decoded[name_start : name_start + 20].split(b"\0", 1)[0]
        names.append(raw_name.decode("cp1252", errors="replace").strip())
        cursor.skip(200)
    return tuple(names)


def campaign_side_teams(teams: tuple[TeamInfo, ...]) -> dict[str, set[int]]:
    """Resolve BLUFOR and REDFOR team IDs from the campaign's relationships.

    Falcon's team slot 2 is the BLUFOR reference team. Its allied/friendly
    coalition members form BLUFOR; teams it marks hostile/at-war form REDFOR.
    This correctly follows coalition membership when several countries share a
    side and also handles sparse saves where only one REDFOR country is active.
    """
    by_who = {team.who: team for team in teams}
    reference = by_who.get(2)
    if reference is None:
        raise BinaryFormatError("Campaign has no BLUFOR reference team (team 2).")
    blufor = {
        team.who
        for team in teams
        if team.who != 0
        and (
            team.coalition == reference.coalition
            or (
                team.who < len(reference.stances)
                and reference.stances[team.who] in {1, 2}
            )
        )
    }
    redfor = {
        team.who
        for team in teams
        if team.who != 0
        and any(
            team.who < len(by_who[blue].stances)
            and by_who[blue].stances[team.who] in {4, 5}
            for blue in blufor
            if blue in by_who
        )
    }
    if not blufor:
        raise BinaryFormatError("No BLUFOR teams could be resolved from the campaign.")
    return {"blufor": blufor, "redfor": redfor}


def opposing_teams(teams: tuple[TeamInfo, ...], selected_teams: set[int]) -> set[int]:
    """Return teams marked hostile/at-war by any selected reference team."""
    by_who = {team.who: team for team in teams}
    enemies: set[int] = set()
    for who in selected_teams:
        team = by_who.get(who)
        if team is not None:
            enemies.update(
                index for index, stance in enumerate(team.stances)
                if index != 0 and stance in {4, 5}
            )
    return enemies

