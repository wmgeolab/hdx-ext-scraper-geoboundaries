"""Validate explicit, release-bound retirement of historical managed HDX links."""

import json
import re
from dataclasses import dataclass
from uuid import UUID

from hdx.scraper.geoboundaries.pipeline import Blocked

SNAPSHOT = re.compile(r"[a-f0-9]{64}")
VERSION = re.compile(r"\d+\.\d+(?:\.\d+)?")
SUFFIXES = {"_simplified.geojson", ".geojson", ".topojson", "-all.zip"}


@dataclass(frozen=True)
class Retirements:
    records: dict
    active: bool

    def for_country(self, iso3):
        return self.records.get(iso3, {})


def load_retirements(path, site, release, layers, crosswalk):
    """Permit only inventoried IDs with the exact old URL, and only on the pinned target.

    Later releases may recognize already-retired crosswalk IDs, but cannot remove
    any still-present resource using this older manifest.
    """
    data = json.loads(path.read_text(encoding="utf-8"))
    source, target = data["from_version"], data["target_version"]
    old_snapshot, target_snapshot = data["from_snapshot"], data["target_snapshot"]
    if (
        data["schema"] != 1
        or data["site"] != "prod"
        or site != "prod"
        or not VERSION.fullmatch(source)
        or not VERSION.fullmatch(target)
        or not SNAPSHOT.fullmatch(old_snapshot)
        or not SNAPSHOT.fullmatch(target_snapshot)
        or old_snapshot == target_snapshot
    ):
        raise Blocked("Invalid production retirement manifest")
    version_tuple = lambda version: tuple(int(n) for n in version.split("."))
    if version_tuple(source) >= version_tuple(target):
        raise Blocked("Retirement manifest does not advance the numbered release")
    active = release.version == target and release.snapshot == target_snapshot
    if release.version == target and not active:
        raise Blocked("Retirement target snapshot disagrees with the numbered release")
    eligible = version_tuple(release.version) >= version_tuple(target)
    layer_keys = {(layer["boundaryISO"], layer["boundaryType"]) for layer in layers}
    records = {}
    seen_ids = set()
    for row in data["records"]:
        iso3, package_id = row["iso3"], row["package_id"]
        inventory = crosswalk.get(iso3)
        if (
            iso3 in records
            or not inventory
            or package_id != inventory["package_id"]
            or not row["resources"]
        ):
            raise Blocked(f"{iso3}: retirement package does not match the crosswalk")
        inventoried = {r["id"] for r in inventory["resources"]}
        group = {}
        levels = {}
        for resource in row["resources"]:
            rid, name, url = resource["id"], resource["name"], resource["url"]
            match = re.fullmatch(
                rf"geoBoundaries-{iso3}-(ADM[0-5])(_simplified\.geojson|\.geojson|\.topojson|-all\.zip)",
                name,
            )
            if (
                str(UUID(rid)) != rid
                or rid not in inventoried
                or rid in seen_ids
                or not match
            ):
                raise Blocked(
                    f"{iso3}: invalid or duplicated retirement resource identity"
                )
            level, suffix = match.groups()
            expected = f"https://www.geoboundaries.org/data/snapshots/{old_snapshot}/gbOpen/{iso3}/{level}/{name}"
            if url != expected or suffix in levels.setdefault(level, set()):
                raise Blocked(
                    f"{iso3}: retirement URL or format does not match the historical layer"
                )
            if active and (iso3, level) in layer_keys:
                raise Blocked(
                    f"{iso3} {level}: retirement would remove a current layer"
                )
            levels[level].add(suffix)
            group[rid] = resource
            seen_ids.add(rid)
        if any(suffixes != SUFFIXES for suffixes in levels.values()):
            raise Blocked(
                f"{iso3}: retirement must enumerate all four historical formats"
            )
        records[iso3] = group
    if not records:
        raise Blocked("Empty retirement manifest")
    return Retirements(records if eligible else {}, active)
