"""Plan changes against HDX package and resource identities before applying them."""

import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import urlsplit
from uuid import UUID

from hdx.data.dataset import Dataset

from hdx.scraper.geoboundaries.pipeline import (
    ISO3_PATTERN,
    OWNER_ORG,
    Blocked,
    dataset_slug,
)

LEGACY_PREFIX = "geoboundaries-admin-boundaries-for-"
NEW_SUFFIX = "-geoboundaries-subnational-administrative-boundaries"
SCRIPT = "hdx-ext-scraper-geoboundaries"
RESOURCE_KEYS = ("name", "url", "description", "format")
MANAGED_NAME = re.compile(
    r"geoboundaries-([a-z]{3})-adm[0-5](?:_simplified\.geojson|\.geojson|\.topojson|-all\.zip)",
    re.IGNORECASE,
)
SLUG = re.compile(r"[a-z0-9][a-z0-9-]+")


def package_iso3(data):
    groups = [group["name"].upper() for group in data["groups"]]
    if (
        data["owner_org"] != OWNER_ORG
        or data["state"] != "active"
        or len(groups) != 1
        or not ISO3_PATTERN.fullmatch(groups[0])
    ):
        raise Blocked(
            f"{data['name']}: unexpected organization, state or country groups"
        )
    return groups[0]


def index_packages(configuration):
    """Search both slug families across HDX, including matches outside our organization."""
    packages = {}
    package_ids = set()
    count = None
    while count is None or len(packages) < count:
        page = configuration.call_remoteckan(
            "package_search",
            {
                "q": f"name:{LEGACY_PREFIX}* OR name:*{NEW_SUFFIX}",
                "rows": 100,
                "start": len(packages),
                "sort": "name asc",
            },
        )
        if count is not None and (count != page["count"] or not page["results"]):
            raise Blocked("HDX package search changed while paging")
        count = page["count"]
        for data in page["results"]:
            iso3 = package_iso3(data)
            slug = data["name"]
            if not (slug.startswith(LEGACY_PREFIX) or slug == dataset_slug(iso3)):
                raise Blocked(f"{slug}: slug disagrees with its HDX country group")
            if iso3 in packages or data["id"] in package_ids:
                raise Blocked(f"{iso3}: duplicate or ambiguous HDX packages")
            package_ids.add(data["id"])
            packages[iso3] = data
    if len(packages) != count:
        raise Blocked("HDX package search returned an inconsistent total")
    return packages


def resource_ids(resources):
    ids = {str(UUID(resource["id"])) for resource in resources}
    if len(ids) != len(resources):
        raise Blocked("Duplicate HDX resource IDs")
    return ids


def save_inventory(path, site, release, packages):
    records = []
    for iso3, package in sorted(packages.items()):
        if not package["name"].startswith(LEGACY_PREFIX):
            raise Blocked(f"{iso3}: inventory needs the original legacy package")
        resource_ids(package["resources"])
        records.append(
            {
                "iso3": iso3,
                "old_slug": package["name"],
                "new_slug": dataset_slug(iso3),
                "package_id": str(UUID(package["id"])),
                "resources": [
                    {key: resource.get(key) for key in ("id", *RESOURCE_KEYS)}
                    for resource in package["resources"]
                ],
                "metadata": {
                    key: package.get(key)
                    for key in (
                        "title",
                        "notes",
                        "dataset_date",
                        "dataset_source",
                        "license_id",
                        "license_other",
                        "caveats",
                        "methodology",
                        "methodology_other",
                        "data_update_frequency",
                        "subnational",
                        "owner_org",
                        "maintainer",
                        "private",
                        "tags",
                        "groups",
                    )
                },
            }
        )
    if not records:
        raise Blocked("No legacy geoBoundaries packages found to inventory")
    inventory = {
        "schema": 1,
        "site": site,
        "collected_at": datetime.now(UTC).isoformat(),
        "release": release.version,
        "snapshot": release.snapshot,
        "records": records,
    }
    with path.open("x", encoding="utf-8") as file:
        json.dump(inventory, file, indent=2, ensure_ascii=False)
        file.write("\n")
    return len(records)


def load_inventory(path, site):
    inventory = json.loads(path.read_text(encoding="utf-8"))
    if (
        inventory["schema"] != 1
        or inventory["site"] != site
        or not inventory["records"]
    ):
        raise Blocked("Crosswalk is empty, unsupported or belongs to another HDX site")
    records = {}
    old_slugs = set()
    package_ids = set()
    for row in inventory["records"]:
        iso3, old_slug, package_id = row["iso3"], row["old_slug"], row["package_id"]
        if (
            not ISO3_PATTERN.fullmatch(iso3)
            or row["new_slug"] != dataset_slug(iso3)
            or not old_slug.startswith(LEGACY_PREFIX)
            or not SLUG.fullmatch(old_slug)
            or str(UUID(package_id)) != package_id
            or iso3 in records
            or old_slug in old_slugs
            or package_id in package_ids
        ):
            raise Blocked("Invalid or duplicate crosswalk entry")
        resource_ids(row["resources"])
        records[iso3] = row
        old_slugs.add(old_slug)
        package_ids.add(package_id)
    return records


def show_new(iso3):
    slug = dataset_slug(iso3)
    dataset = Dataset.read_from_hdx(slug)
    if dataset is not None and (
        dataset["name"] != slug or package_iso3(dataset.data) != iso3
    ):
        raise Blocked(f"{iso3}: new slug resolved to an unexpected HDX package")
    return dataset


def verify_migration(records, indexed, retirements=None):
    legacy = [
        iso3
        for iso3, package in indexed.items()
        if package["name"].startswith(LEGACY_PREFIX)
    ]
    if legacy:
        raise Blocked(
            f"Legacy HDX packages still present for {', '.join(sorted(legacy))}"
        )
    verified = {}
    for iso3, row in records.items():
        dataset = show_new(iso3)
        if dataset is None or dataset["id"] != row["package_id"]:
            raise Blocked(
                f"{iso3}: migrated slug does not resolve to its inventoried package UUID"
            )
        if indexed.get(iso3, {}).get("id") != row["package_id"]:
            raise Blocked(
                f"{iso3}: HDX search and new slug disagree on the migrated package UUID"
            )
        if Dataset.read_from_hdx(row["old_slug"]) is not None:
            raise Blocked(f"{iso3}: old slug still resolves on HDX")
        retired_ids = set(retirements.for_country(iso3)) if retirements else set()
        if not resource_ids(row["resources"]) - retired_ids <= resource_ids(
            dataset.get_resources()
        ):
            raise Blocked(
                f"{iso3}: inventoried resource IDs are missing after the rename"
            )
        verified[iso3] = dataset
    return verified


def owned_link(resource, iso3):
    name = resource.get("name") or ""
    url = urlsplit(resource.get("url") or "")
    filename = url.path.rsplit("/", 1)[-1]
    match = MANAGED_NAME.fullmatch(filename)
    if not match or match[1].upper() != iso3 or resource.get("url_type") == "upload":
        return False
    if not (
        url.hostname in {"geoboundaries.org", "www.geoboundaries.org"}
        or (
            url.hostname in {"github.com", "raw.githubusercontent.com"}
            and url.path.lower().startswith("/wmgeolab/geoboundaries/")
        )
    ):
        return False
    if name.casefold() != filename.casefold():
        raise Blocked(f"{iso3}: a geoBoundaries link has an unexpected resource name")
    return True


def field_changes(existing, desired):
    changes = {}
    for key, value in desired.items():
        old = existing.get(key)
        if key in {"tags", "groups"}:
            old_by_name = {item["name"]: item for item in old or []}
            new_by_name = {item["name"]: item for item in value}
            if key == "tags":
                # Keep the crisis tags that the baseline HDX SDK update preserves.
                new_by_name = {
                    name: item
                    for name, item in old_by_name.items()
                    if name.startswith("crisis-")
                } | new_by_name
            if old_by_name.keys() == new_by_name.keys():
                continue
            value = list(new_by_name.values())
        elif key == "format" and isinstance(old, str):
            old = old.lower()
        elif key == "notes" and isinstance(old, str):
            # CKAN may trim trailing whitespace or normalize line endings.
            if old.replace("\r\n", "\n").strip() == value.strip():
                continue
        if old != value:
            changes[key] = value
    return changes


@dataclass
class Plan:
    iso3: str
    action: str
    detail: str
    update: dict | None = None
    match: dict | None = None
    resource_patches: dict | None = None
    retired_ids: tuple = ()


def plan_dataset(iso3, desired, existing, retirements=None, allow_retirement=False):
    retirements = retirements or {}
    resources = {
        resource["name"].casefold(): dict(resource)
        for resource in desired.get_resources()
    }
    if len(resources) != len(desired.get_resources()):
        raise Blocked(f"{iso3}: duplicate desired resource names")
    if existing is None:
        for resource in resources.values():
            resource.update(url_type="api", resource_type="api")
        return Plan(
            iso3,
            "create",
            "new package",
            desired.data | {"state": "active", "resources": list(resources.values())},
        )

    resource_ids(existing.get_resources())
    update = field_changes(existing.data, desired.data)
    update.pop("name", None)
    desired_names = set(resources)
    retired_names = {resource["name"].casefold() for resource in retirements.values()}
    resource_patches = {}
    retired_ids = []
    seen_owned_names = set()
    for resource in existing.get_resources():
        name = (resource.get("name") or "").casefold()
        approved = retirements.get(resource["id"]) if allow_retirement else None
        if approved and (
            not owned_link(resource, iso3)
            or resource["name"] != approved["name"]
            or resource["url"] != approved["url"]
            or name in desired_names
        ):
            raise Blocked(
                f"{iso3}: retirement resource identity or historical URL changed"
            )
        if not owned_link(resource, iso3):
            if name in desired_names or name in retired_names:
                raise Blocked(
                    f"{iso3}: a manually maintained resource uses a managed name"
                )
            continue
        if name in seen_owned_names:
            raise Blocked(
                f"{iso3}: unexpected removal or duplicate managed resource {resource['name']}"
            )
        seen_owned_names.add(name)
        if name not in resources and approved:
            retired_ids.append(resource["id"])
            continue
        if name not in resources:
            raise Blocked(
                f"{iso3}: unexpected removal or duplicate managed resource {resource['name']}"
            )
        changes = field_changes(resource, resources.pop(name))
        if changes:
            resource_patches[f"update__resources__{resource['id']}"] = changes
    changed_count = len(resource_patches)
    if resources:
        resource_patches["update__resources__extend"] = [
            resource | {"url_type": "api", "resource_type": "api"}
            for resource in resources.values()
        ]
    if not update and not resource_patches and not retired_ids:
        return Plan(iso3, "skip", "managed metadata and resources unchanged")
    match = {
        "id": existing["id"],
        "name": existing["name"],
        "metadata_modified": existing["metadata_modified"],
        "resources": [{"id": resource["id"]} for resource in existing.get_resources()],
    }
    return Plan(
        iso3,
        "update",
        f"{len(update)} dataset fields, {changed_count} resource updates, {len(resources)} resource additions"
        + (
            f", {len(retired_ids)} approved resource retirements" if retired_ids else ""
        ),
        update,
        match,
        resource_patches,
        tuple(retired_ids),
    )


def apply_plan(plan, writer):
    payload = plan.update | {
        "updated_by_script": f"{writer.get_user_agent()} ({datetime.now(UTC).replace(tzinfo=None).isoformat()})"
    }
    if plan.action == "create":
        # CKAN's create-only action rejects a competing claim on the slug.
        writer.call_remoteckan("package_create", payload)
    else:
        # Match UUID, slug, revision time and resource IDs at their positions on the server.
        revised = Dataset.revise(
            plan.match,
            update=payload,
            filter=[f"-{key}" for key in ("tags", "groups") if key in payload]
            + [f"-resources__{rid}" for rid in plan.retired_ids],
            configuration=writer,
            **plan.resource_patches,
        )
        returned_ids = resource_ids(revised.get_resources())
        retired_ids = set(plan.retired_ids)
        if (
            revised["id"] != plan.match["id"]
            or not resource_ids(plan.match["resources"]) - retired_ids <= returned_ids
            or retired_ids & returned_ids
        ):
            raise Blocked(
                f"{plan.iso3}: HDX returned unexpected package or resource IDs after update"
            )
