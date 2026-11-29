"""Byte-surgical Falcon BMS campaign replenishment engine."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct

from bms_campaign_binary import (
    BinaryFormatError,
    CamFile,
    TheaterCatalog,
    campaign_side_teams,
    opposing_teams,
    parse_team_names,
    parse_units,
    parse_teams,
)


PILOT_STATUSES_TO_REACTIVATE = {1, 2, 3}
SAM_UNIT_CLASS_NAMES = {"air defense", "shorad"}
MAX_GROUND_SUPPLY = 100


@dataclass(frozen=True)
class RestoreOptions:
    human_squadrons: bool = True
    enemy_squadron_stores: bool = False
    enemy_sam_supply: bool = False
    team_ids: tuple[int, ...] | None = None


class CampaignRestoreError(RuntimeError):
    pass


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _airframes(roster: int) -> int:
    return sum((roster >> (index * 2)) & 3 for index in range(16))


def _full_roster(counts: tuple[int, ...]) -> int:
    value = 0
    for index, count in enumerate(counts):
        if not 0 <= count <= 3:
            raise CampaignRestoreError(f"Invalid theater airframe count {count} in slot {index}.")
        value |= count << (index * 2)
    return value


def _pilot_counts(data: bytes | bytearray, offsets: tuple[int, ...]) -> dict[int, int]:
    counts: dict[int, int] = {}
    for offset in offsets:
        status = data[offset]
        counts[status] = counts.get(status, 0) + 1
    return counts


def is_theater_data_folder(path: Path) -> bool:
    objects = path / "TerrData" / "Objects"
    return all(item.is_file() for item in (
        path / "Campaign" / "Strings.txt",
        objects / "Falcon4_CT.xml",
        objects / "Falcon4_UCD.xml",
        objects / "Falcon4_SSD.xml",
    ))


def infer_theater_folder(cam_path: Path) -> Path | None:
    for candidate in cam_path.resolve().parents:
        if is_theater_data_folder(candidate):
            return candidate
    return None


def inspect_campaign_teams(cam_path: str | Path) -> dict[str, object]:
    """Read a CAM's teams without changing the campaign file."""
    cam_path = Path(cam_path).expanduser().resolve()
    try:
        container = CamFile(cam_path.read_bytes())
        version = container.version()
        teams = parse_teams(container.one(".tea").raw, version)
        team_names = parse_team_names(container.one(".cmp").raw, version)
        sides = campaign_side_teams(teams)
    except (OSError, BinaryFormatError, struct.error) as exc:
        raise CampaignRestoreError(str(exc)) from exc
    rows = []
    for team in teams:
        if team.who == 0:
            continue
        affiliation = (
            "BLUFOR" if team.who in sides["blufor"]
            else "REDFOR" if team.who in sides["redfor"]
            else "unaligned"
        )
        rows.append({
            "team_id": team.who,
            "name": team_names[team.who] or f"Team {team.who}",
            "coalition": team.coalition,
            "affiliation": affiliation,
            "default_selected": team.who in sides["blufor"],
        })
    return {
        "campaign": str(cam_path),
        "teams": rows,
        "default_team_ids": sorted(sides["blufor"]),
    }


def restore_campaign(
    cam_path: str | Path,
    theater_folder: str | Path,
    options: RestoreOptions,
    *,
    backup: bool = True,
) -> dict[str, object]:
    cam_path = Path(cam_path).expanduser().resolve()
    theater_folder = Path(theater_folder).expanduser().resolve()
    if not cam_path.is_file() or cam_path.suffix.lower() != ".cam":
        raise CampaignRestoreError(f"Not a campaign CAM file: {cam_path}")
    if not is_theater_data_folder(theater_folder):
        raise CampaignRestoreError(f"Not a Falcon BMS theater Data folder: {theater_folder}")
    if not any((
        options.human_squadrons,
        options.enemy_squadron_stores,
        options.enemy_sam_supply,
    )):
        raise CampaignRestoreError("Select at least one restoration option.")
    try:
        source_blob = cam_path.read_bytes()
        container = CamFile(source_blob)
        version = container.version()
        if version not in {109, 110}:
            raise BinaryFormatError(
                f"Campaign container version {version} is not supported by the "
                "BMS 4.38/4.38 U2 parser (expected 109 or 110)."
            )
        catalog = TheaterCatalog(theater_folder)
        uni_entry = container.one(".uni")
        assert uni_entry.decoded is not None and uni_entry.record_count is not None
        original_uni = uni_entry.decoded
        units = parse_units(original_uni, uni_entry.record_count, catalog)
        teams = parse_teams(container.one(".tea").raw, version)
        team_names = parse_team_names(container.one(".cmp").raw, version)
        side_teams = campaign_side_teams(teams)
    except (OSError, BinaryFormatError, struct.error) as exc:
        raise CampaignRestoreError(str(exc)) from exc

    available_team_ids = {team.who for team in teams if team.who != 0}
    selected_team_ids = (
        set(side_teams["blufor"])
        if options.team_ids is None
        else set(options.team_ids)
    )
    invalid_team_ids = selected_team_ids - available_team_ids
    if invalid_team_ids:
        raise CampaignRestoreError(
            f"Selected team ID(s) are not present in this campaign: "
            f"{', '.join(str(value) for value in sorted(invalid_team_ids))}."
        )
    if not selected_team_ids:
        raise CampaignRestoreError("Select at least one campaign team.")
    all_human_squadrons = [
        unit for unit in units if unit.kind == "squadron" and unit.human
    ]
    human_squadrons = [
        unit for unit in all_human_squadrons if unit.owner in selected_team_ids
    ]
    all_human_owners = {unit.owner for unit in all_human_squadrons}
    human_owners = {unit.owner for unit in human_squadrons}
    needs_enemy = options.enemy_squadron_stores or options.enemy_sam_supply
    hostile_owners = opposing_teams(teams, selected_team_ids) if needs_enemy else set()
    if needs_enemy and not hostile_owners:
        raise CampaignRestoreError("No hostile/at-war teams were found for the selected teams.")

    modified_uni = bytearray(original_uni)
    targeted: set[int] = set()
    changes: list[dict[str, object]] = []
    for unit in units:
        if (
            unit.kind == "squadron" and options.human_squadrons and unit.human
            and unit.owner in selected_team_ids
        ):
            if unit.stores_offset is None or unit.stores_index is None:
                raise CampaignRestoreError(f"Squadron {unit.campaign_id} has no stores metadata.")
            template = catalog.stores.get(unit.stores_index)
            if template is None:
                raise CampaignRestoreError(
                    f"Squadron {unit.campaign_id} has no SSD template {unit.stores_index}."
                )
            before_roster = struct.unpack_from("<I", original_uni, unit.roster_offset)[0]
            before_stores = sum(original_uni[unit.stores_offset : unit.stores_offset + 1000])
            before_pilots = _pilot_counts(original_uni, unit.pilot_status_offsets)
            struct.pack_into("<I", modified_uni, unit.roster_offset, _full_roster(unit.element_counts))
            modified_uni[unit.stores_offset : unit.stores_offset + 1000] = template
            reactivated = 0
            for offset in unit.pilot_status_offsets:
                if modified_uni[offset] in PILOT_STATUSES_TO_REACTIVATE:
                    modified_uni[offset] = 0
                    reactivated += 1
            targeted.add(unit.index)
            after_roster = struct.unpack_from("<I", modified_uni, unit.roster_offset)[0]
            changes.append({
                "kind": "human_squadron", "record_index": unit.index,
                "campaign_id": unit.campaign_id, "owner": unit.owner,
                "unit_class": unit.unit_class_name,
                "airframes": [_airframes(before_roster), _airframes(after_roster)],
                "store_total": [before_stores, sum(template)],
                "pilot_statuses": [before_pilots, _pilot_counts(modified_uni, unit.pilot_status_offsets)],
                "pilots_reactivated": reactivated,
                "ucd": unit.unit_class_number, "ssd": unit.stores_index,
            })
        elif (
            unit.kind == "squadron" and options.enemy_squadron_stores
            and unit.owner in hostile_owners
        ):
            if unit.stores_offset is None or unit.stores_index is None:
                raise CampaignRestoreError(f"Squadron {unit.campaign_id} has no stores metadata.")
            template = catalog.stores.get(unit.stores_index)
            if template is None:
                raise CampaignRestoreError(
                    f"Squadron {unit.campaign_id} has no SSD template {unit.stores_index}."
                )
            before = sum(original_uni[unit.stores_offset : unit.stores_offset + 1000])
            modified_uni[unit.stores_offset : unit.stores_offset + 1000] = template
            targeted.add(unit.index)
            changes.append({
                "kind": "enemy_squadron_stores", "record_index": unit.index,
                "campaign_id": unit.campaign_id, "owner": unit.owner,
                "unit_class": unit.unit_class_name, "store_total": [before, sum(template)],
                "ucd": unit.unit_class_number, "ssd": unit.stores_index,
            })
        elif (
            unit.kind == "battalion" and options.enemy_sam_supply
            and unit.owner in hostile_owners
            and unit.unit_class_name.strip().lower() in SAM_UNIT_CLASS_NAMES
        ):
            assert unit.supply_offset is not None
            before = original_uni[unit.supply_offset]
            modified_uni[unit.supply_offset] = MAX_GROUND_SUPPLY
            targeted.add(unit.index)
            changes.append({
                "kind": "enemy_sam_supply", "record_index": unit.index,
                "campaign_id": unit.campaign_id, "owner": unit.owner,
                "unit_class": unit.unit_class_name,
                "supply": [before, MAX_GROUND_SUPPLY],
            })

    modified_indexes: set[int] = set()
    for unit in units:
        before = original_uni[unit.start : unit.end]
        after = modified_uni[unit.start : unit.end]
        if before != after:
            modified_indexes.add(unit.index)
            if unit.index not in targeted:
                raise CampaignRestoreError(
                    f"Safety check failed: non-target unit record {unit.index} changed."
                )

    rebuilt = container.rebuild(bytes(modified_uni))
    try:
        validation = CamFile(rebuilt)
        if validation.one(".uni").decoded != bytes(modified_uni):
            raise BinaryFormatError("Rebuilt UNI payload did not validate.")
        for original in container.entries:
            if original is uni_entry:
                continue
            if validation.named(original.name).raw != original.raw:
                raise BinaryFormatError(f"Non-UNI section changed: {original.name}.")
    except BinaryFormatError as exc:
        raise CampaignRestoreError(f"Safety check failed: {exc}") from exc

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_path = cam_path.with_name(f"{cam_path.name}.backup-{stamp}")
    if backup:
        shutil.copy2(cam_path, backup_path)
    temporary = cam_path.with_name(f".{cam_path.name}.restorer-{os.getpid()}.tmp")
    try:
        temporary.write_bytes(rebuilt)
        os.replace(temporary, cam_path)
    finally:
        if temporary.exists():
            temporary.unlink()

    def count(kind: str, *, changed: bool = False) -> int:
        return sum(
            row["kind"] == kind and (not changed or row["record_index"] in modified_indexes)
            for row in changes
        )

    summary: dict[str, object] = {
        "campaign": str(cam_path), "theater": str(theater_folder),
        "backup": str(backup_path) if backup else None,
        "source_sha256": _sha256(source_blob), "output_sha256": _sha256(rebuilt),
        "container_version": version, "options": asdict(options),
        "selection_mode": "default_blufor" if options.team_ids is None else "custom_teams",
        "side_teams": {side: sorted(team_ids) for side, team_ids in side_teams.items()},
        "team_names": {
            str(team_id): team_names[team_id] or f"Team {team_id}"
            for team_id in sorted(available_team_ids)
        },
        "selected_team_ids": sorted(selected_team_ids),
        "selected_team_names": [
            team_names[team_id] or f"Team {team_id}"
            for team_id in sorted(selected_team_ids)
        ],
        "all_human_owners": sorted(all_human_owners),
        "human_owners": sorted(human_owners), "enemy_owners": sorted(hostile_owners),
        "counts": {
            "human_squadrons": count("human_squadron"),
            "enemy_squadrons": count("enemy_squadron_stores"),
            "enemy_sam_battalions": count("enemy_sam_supply"),
        },
        "modified_counts": {
            "human_squadrons": count("human_squadron", changed=True),
            "enemy_squadrons": count("enemy_squadron_stores", changed=True),
            "enemy_sam_battalions": count("enemy_sam_supply", changed=True),
        },
        "validation": {
            "decoded_uni_length_unchanged": len(modified_uni) == len(original_uni),
            "non_target_unit_records_byte_exact": True,
            "non_uni_embedded_entries_raw_byte_exact": True,
            "campaign_posture_sections_touched": False,
        },
        "changes": changes,
    }
    audit = cam_path.with_name(f"{cam_path.stem}.restorer-audit-{stamp}.json")
    audit.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    summary["audit"] = str(audit)
    return summary

