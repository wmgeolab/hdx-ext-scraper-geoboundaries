import json
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

import pytest
from hdx.data.dataset import Dataset

from hdx.scraper.geoboundaries import __main__ as connector
from hdx.scraper.geoboundaries.pipeline import (
    RESOURCE_FIELDS,
    Blocked,
    Release,
    generate_dataset,
    read_release_layers,
)
from hdx.scraper.geoboundaries.publishing import (
    apply_plan,
    index_packages,
    load_inventory,
    plan_dataset,
    save_inventory,
    verify_migration,
)
from hdx.scraper.geoboundaries.retirements import load_retirements

PERU = json.loads((Path(__file__).parent / "fixtures/peru.json").read_text())
SNAPSHOT = PERU[0]["gjDownloadURL"].split("/")[5]
RELEASE = Release("8.0", SNAPSHOT, "gb80", 26, len(PERU))
OLD_SLUG = "geoboundaries-admin-boundaries-for-peru"
PACKAGE_ID = "00000000-0000-4000-8000-000000000100"
TIMESTAMP = "2026-12-14T12:00:00.000000"


class ReleaseFeed:
    def __init__(self, release=RELEASE, layers=None, second_read=None, headers=None):
        self.release = release
        self.layers = deepcopy(PERU if layers is None else layers)
        self.second_read = second_read or release
        self.headers = headers or {
            "X-GB-Version": release.alias,
            "X-GB-Snapshot": release.snapshot,
        }
        self.catalog_reads = 0

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def download_json(self, url, **kwargs):
        if url == "layers":
            return self.layers
        release = self.release if self.catalog_reads == 0 else self.second_read
        self.catalog_reads += 1
        numbered = {
            "version": release.version,
            "snapshotId": release.snapshot,
            "kind": "annual",
            "id": release.alias,
            "availability": {
                "products": ["gbOpen"],
                "metadataRecords": release.layer_count,
            },
        }
        return {
            "generation": release.generation,
            "current": release.alias,
            "currentRelease": numbered | {"id": "current"},
            "releases": [numbered],
        }

    def get_header(self, name):
        return self.headers.get(name)


@pytest.fixture
def desired(configuration):
    _, dataset, _, notes = generate_dataset("PER", PERU, RELEASE.label)
    dataset.update_from_yaml(connector.CONFIG / "hdx_dataset_static.yaml")
    dataset["notes"] = f"{notes}\n\n{dataset['notes']}"
    return dataset


@pytest.fixture
def existing(desired):
    dataset = deepcopy(desired.data)
    dataset.update(
        id=PACKAGE_ID,
        state="active",
        metadata_modified=TIMESTAMP,
        unknown_field="curated",
    )
    dataset["resources"] = [
        dict(resource)
        | {"id": str(UUID(int=index)), "format": resource["format"].upper()}
        for index, resource in enumerate(desired.get_resources(), start=1)
    ]
    dataset["resources"].insert(
        1,
        {
            "id": str(UUID(int=100)),
            "name": "Human-maintained guidance",
            "format": "PDF",
            "url": "https://example.org/guidance",
            "description": "",
            "url_type": "upload",
        },
    )
    return dataset


@pytest.fixture
def crosswalk(tmp_path, existing):
    old = existing | {"name": OLD_SLUG}
    path = tmp_path / "inventory.json"
    assert save_inventory(path, "prod", RELEASE, {"PER": old}) == 1
    return path


class FakeHDX:
    """Apply CKAN's ID-addressed revise patches in memory, using the real SDK call."""

    def __init__(self, package):
        self.package = deepcopy(package)
        self.writes = []

    def get_user_agent(self):
        return "HDXPythonLibrary/6.8.0-hdx-ext-scraper-geoboundaries"

    def call_remoteckan(self, action, data, **kwargs):
        self.writes.append(action)
        if action == "package_create":
            assert data["name"] != self.package["name"]
            self.package = deepcopy(data)
            return self.package
        assert action == "package_revise"
        match = json.loads(data["match"])
        assert match["id"] == self.package["id"]
        assert match["name"] == self.package["name"]
        assert match["metadata_modified"] == self.package["metadata_modified"]
        assert match["resources"] == [
            {"id": item["id"]} for item in self.package["resources"]
        ]
        update = json.loads(data["update"])
        assert "resources" not in update
        self.package.update(update, metadata_modified="updated")
        for pattern in json.loads(data.get("filter", "[]")):
            if pattern.startswith("-resources__"):
                rid = pattern.removeprefix("-resources__")
                assert sum(r["id"] == rid for r in self.package["resources"]) == 1
                self.package["resources"] = [
                    r for r in self.package["resources"] if r["id"] != rid
                ]
        for key, value in data.items():
            if key == "update__resources__extend":
                for index, resource in enumerate(json.loads(value), start=200):
                    self.package["resources"].append(
                        resource | {"id": str(UUID(int=index))}
                    )
            elif key.startswith("update__resources__"):
                resource_id = key.removeprefix("update__resources__")
                resource = next(
                    x for x in self.package["resources"] if x["id"] == resource_id
                )
                resource.update(json.loads(value))
        return {"package": deepcopy(self.package)}


def test_release_and_peru_metadata(desired):
    release, layers = read_release_layers(
        ReleaseFeed(), {"availability_url": "catalog", "url": "layers"}
    )
    assert release == RELEASE
    assert layers == PERU
    assert desired["license_id"] == "hdx-other"
    assert "geoBoundaries gbOpen 8.0" in desired["notes"]
    resources = desired.get_resources()
    assert len(resources) == 12
    assert {r["url"] for r in resources} == {
        x[k] for x in PERU for k in RESOURCE_FIELDS
    }
    for level in PERU:
        assert level["boundaryLicense"] in desired["notes"]
        assert all(
            level["boundaryLicense"] in r["description"]
            for r in resources
            if level["boundaryType"] in r["name"]
        )


@pytest.mark.parametrize("field", RESOURCE_FIELDS)
def test_wrong_snapshot_or_moving_download_blocks(field):
    layers = deepcopy(PERU)
    layers[0][field] = layers[0][field].replace(f"snapshots/{SNAPSHOT}", "current")
    with pytest.raises(Blocked, match=field):
        read_release_layers(
            ReleaseFeed(layers=layers), {"availability_url": "catalog", "url": "layers"}
        )


@pytest.mark.parametrize(
    "after", [replace(RELEASE, generation=27), replace(RELEASE, version="8.1")]
)
def test_catalog_changes_mid_read_block(after):
    with pytest.raises(Blocked, match="changed during"):
        read_release_layers(
            ReleaseFeed(second_read=after),
            {"availability_url": "catalog", "url": "layers"},
        )


def test_nightly_or_wrong_response_release_blocks():
    config = {"availability_url": "catalog", "url": "layers"}
    with pytest.raises(Blocked, match="numbered"):
        read_release_layers(
            ReleaseFeed(release=replace(RELEASE, alias="nightly")), config
        )
    with pytest.raises(Blocked, match="disagrees"):
        read_release_layers(
            ReleaseFeed(headers={"X-GB-Version": "gb81", "X-GB-Snapshot": SNAPSHOT}),
            config,
        )


def test_identical_and_metadata_only_reruns(desired, existing):
    hdx = FakeHDX(existing)
    assert plan_dataset("PER", desired, Dataset(deepcopy(hdx.package))).action == "skip"
    assert hdx.writes == []
    desired["notes"] += "\nProvenance correction"
    plan = plan_dataset("PER", desired, Dataset(deepcopy(hdx.package)))
    assert plan.match["id"] == PACKAGE_ID
    assert plan.action == "update"
    assert plan.update == {"notes": desired["notes"]}
    assert plan.resource_patches == {}
    apply_plan(plan, hdx)
    assert hdx.package["resources"] == existing["resources"]
    assert hdx.package["unknown_field"] == "curated"
    assert plan_dataset("PER", desired, Dataset(deepcopy(hdx.package))).action == "skip"
    assert hdx.writes == ["package_revise"]


def test_resource_correction_preserves_manual_content_and_ids(desired, existing):
    existing["resources"][0]["description"] = "Stale description"
    existing["resources"].pop()
    hdx = FakeHDX(existing)
    plan = plan_dataset("PER", desired, Dataset(deepcopy(hdx.package)))
    assert plan.action == "update"
    assert plan.update == {}
    apply_plan(plan, hdx)
    assert hdx.package["resources"][1] == existing["resources"][1]
    assert hdx.package["resources"][0]["id"] == existing["resources"][0]["id"]
    assert len(hdx.package["resources"]) == len(existing["resources"]) + 1
    assert plan_dataset("PER", desired, Dataset(deepcopy(hdx.package))).action == "skip"


@pytest.mark.parametrize("duplicate", [False, True])
def test_stale_or_duplicate_resource_blocks(desired, existing, duplicate):
    if duplicate:
        extra = existing["resources"][0] | {"id": str(UUID(int=101))}
    else:
        old = existing["resources"][0]
        extra = old | {
            "id": str(UUID(int=101)),
            "name": old["name"].replace("ADM0", "ADM5"),
            "url": old["url"].replace("ADM0", "ADM5"),
        }
    existing["resources"].append(extra)
    with pytest.raises(
        Blocked, match="unexpected removal or duplicate managed resource"
    ):
        plan_dataset("PER", desired, Dataset(existing))


def test_manual_resource_name_collision_blocks(desired, existing):
    existing["resources"][1]["name"] = existing["resources"][0]["name"]
    with pytest.raises(
        Blocked, match="manually maintained resource uses a managed name"
    ):
        plan_dataset("PER", desired, Dataset(existing))


def test_two_package_slugs_for_same_country_block(existing):
    rows = [existing, existing | {"name": OLD_SLUG, "id": str(UUID(int=500))}]
    configuration = SimpleNamespace(
        call_remoteckan=lambda *_: {"count": 2, "results": rows}
    )
    with pytest.raises(Blocked, match="duplicate or ambiguous"):
        index_packages(configuration)


@pytest.mark.parametrize(
    "status", ["same", "missing", "wrong-id", "missing-resource", "legacy"]
)
def test_migration_identity(monkeypatch, crosswalk, existing, status):
    records = load_inventory(crosswalk, "prod")
    assert records["PER"]["old_slug"] == OLD_SLUG
    assert records["PER"]["new_slug"] == existing["name"]
    assert records["PER"]["package_id"] == PACKAGE_ID

    migrated = deepcopy(existing)
    if status == "wrong-id":
        migrated["id"] = str(UUID(int=500))
    if status == "missing-resource":
        migrated["resources"].pop()

    def read(identifier):
        if identifier == existing["name"] and status != "missing":
            return Dataset(deepcopy(migrated))
        if identifier == OLD_SLUG and status == "legacy":
            return Dataset(existing | {"name": OLD_SLUG})
        return None

    monkeypatch.setattr(Dataset, "read_from_hdx", read)
    if status == "same":
        assert verify_migration(records, {"PER": existing})["PER"]["id"] == PACKAGE_ID
    else:
        with pytest.raises(
            Blocked, match="inventoried package UUID|resource IDs|old slug"
        ):
            verify_migration(records, {"PER": existing})


def test_kosovo_lookup_skip(configuration):
    layer = PERU[0] | {"boundaryISO": "XKX"}
    (plan,) = connector.build_plan([layer], RELEASE, {}, None, only="XKX")
    assert (plan.action, plan.detail) == ("skip", "unsupported HDX country lookup")


def test_write_create_uses_create_only_action(desired, existing):
    plan = plan_dataset("PER", desired, None)
    hdx = FakeHDX(existing | {"name": OLD_SLUG})
    apply_plan(plan, hdx)
    assert hdx.writes == ["package_create"]
    assert hdx.package["name"] == desired["name"]
    assert len(hdx.package["resources"]) == 12


def test_read_only_entry_point_plan_never_writes(
    monkeypatch, caplog, configuration, existing
):
    monkeypatch.setattr(connector.Configuration, "create", lambda **options: None)
    configuration.update(url="layers", availability_url="catalog")
    monkeypatch.setattr(connector, "Download", lambda **options: ReleaseFeed())
    monkeypatch.setattr(
        connector,
        "index_packages",
        lambda config: {"PER": existing | {"name": OLD_SLUG}},
    )
    monkeypatch.setattr(
        connector, "apply_plan", lambda *_: pytest.fail("Unexpected write")
    )
    caplog.set_level("INFO")
    connector.run(
        SimpleNamespace(
            hdx_site="prod",
            write=False,
            inventory=None,
            crosswalk=None,
            only="PER",
            start="RESET",
        )
    )
    assert "Planned create=0, update=1, skip=0, failure=0" in caplog.text
    assert "Actual create=0, update=0, skip=0, failure=0" in caplog.text


def test_fixture_pilot_repeat_and_final_catalog_gate(
    monkeypatch,
    caplog,
    configuration,
    crosswalk,
    existing,
):
    existing["notes"] = "Legacy notes"
    hdx = FakeHDX(existing)
    hdx.setup_session_remoteckan = lambda: None
    hdx.remoteckan = lambda: SimpleNamespace(
        session=SimpleNamespace(hooks={"response": []})
    )

    class Config:
        create = staticmethod(lambda **options: None)
        read = staticmethod(lambda: configuration)

        def __new__(cls, **options):
            assert options["hdx_key_prod"] == "fixture-key"
            assert options["hdx_site"] == "prod"
            return hdx

    monkeypatch.setattr(connector, "Configuration", Config)
    configuration.update(url="layers", availability_url="catalog")
    monkeypatch.setattr(
        connector, "index_packages", lambda config: {"PER": deepcopy(hdx.package)}
    )
    monkeypatch.setattr(
        Dataset,
        "read_from_hdx",
        lambda identifier: (
            Dataset(deepcopy(hdx.package)) if identifier == existing["name"] else None
        ),
    )
    monkeypatch.setenv("HDX_SITE", "prod")
    monkeypatch.setenv("HDX_LEGACY_WRITER_OFF", "true")
    monkeypatch.setenv("HDX_KEY", "fixture-key")
    args = SimpleNamespace(
        hdx_site="prod",
        write=True,
        inventory=None,
        crosswalk=crosswalk,
        only="PER",
        start="RESET",
    )
    caplog.set_level("INFO")

    class CatalogChangesAfterPlanning(ReleaseFeed):
        def download_json(self, url, **kwargs):
            data = super().download_json(url, **kwargs)
            if url == "catalog" and self.catalog_reads == 3:
                data["generation"] += 1
            return data

    monkeypatch.setattr(
        connector, "Download", lambda **options: CatalogChangesAfterPlanning()
    )
    with pytest.raises(SystemExit, match="1"):
        connector.run(args)
    assert hdx.writes == []
    assert "Actual create=0, update=0, skip=0, failure=1" in caplog.text

    monkeypatch.setattr(connector, "Download", lambda **options: ReleaseFeed())
    connector.run(args)
    assert hdx.writes == ["package_revise"]
    assert "Actual create=0, update=1, skip=0, failure=0" in caplog.text
    connector.run(args)
    assert hdx.writes == ["package_revise"]
    assert "Actual create=0, update=0, skip=1, failure=0" in caplog.text
    assert "fixture-key" not in caplog.text


@pytest.fixture
def retirement_case(tmp_path, desired, existing):
    retired = {}
    for idx, original in enumerate(desired.get_resources()[:4], 500):
        resource = dict(original)
        resource.update(
            id=str(UUID(int=idx)),
            name=resource["name"].replace("ADM0", "ADM5"),
            url=resource["url"].replace("ADM0", "ADM5"),
            url_type="api",
        )
        existing["resources"].append(resource)
        retired[resource["id"]] = {key: resource[key] for key in ("id", "name", "url")}
    path = tmp_path / "retirements.json"
    target = replace(RELEASE, version="9.0", alias="gb90", snapshot="a" * 64)
    manifest = {
        "schema": 1,
        "site": "prod",
        "from_version": RELEASE.version,
        "from_snapshot": SNAPSHOT,
        "target_version": target.version,
        "target_snapshot": target.snapshot,
        "records": [
            {
                "iso3": "PER",
                "package_id": PACKAGE_ID,
                "resources": list(retired.values()),
            }
        ],
    }
    path.write_text(json.dumps(manifest))
    inventory = tmp_path / "crosswalk.json"
    save_inventory(inventory, "prod", RELEASE, {"PER": existing | {"name": OLD_SLUG}})
    records = load_inventory(inventory, "prod")
    return SimpleNamespace(
        path=path,
        release=target,
        manifest=manifest,
        records=records,
        retired=retired,
        inventory=inventory,
    )


def test_explicit_retirement_preserves_current_and_manual_ids(
    desired, existing, retirement_case
):
    case = retirement_case
    manifest = load_retirements(case.path, "prod", case.release, PERU, case.records)
    assert manifest.active
    hdx = FakeHDX(existing)
    existing_ids = {r["id"] for r in existing["resources"]}
    plan = plan_dataset(
        "PER", desired, Dataset(existing), manifest.for_country("PER"), manifest.active
    )
    assert set(plan.retired_ids) == set(case.retired)
    # A write can remove only the four explicitly matched IDs via CKAN's revise filters.
    apply_plan(plan, hdx)
    assert {r["id"] for r in hdx.package["resources"]} == existing_ids - set(
        case.retired
    )
    assert hdx.package["resources"][1] == existing["resources"][1]
    assert (
        plan_dataset(
            "PER",
            desired,
            Dataset(hdx.package),
            manifest.for_country("PER"),
            manifest.active,
        ).action
        == "skip"
    )


@pytest.mark.parametrize(
    "change", ["id", "name", "url", "upload", "duplicate", "unapproved"]
)
def test_unexpected_retirement_still_blocks(desired, existing, retirement_case, change):
    retired = retirement_case.retired
    extra = existing["resources"][-1]
    if change == "id":
        extra["id"] = str(UUID(int=999))
    elif change == "name":
        extra["name"] = "Human guidance"
    elif change == "url":
        extra["url"] = extra["url"].replace(SNAPSHOT, "b" * 64)
    elif change == "upload":
        extra["url_type"] = "upload"
    elif change == "duplicate":
        existing["resources"].append(extra | {"id": str(UUID(int=999))})
    else:
        retired = {}
    with pytest.raises(Blocked):
        plan_dataset("PER", desired, Dataset(existing), retired, True)


@pytest.mark.parametrize(
    "change",
    [
        "wrong snapshot",
        "current layer",
        "wrong package",
        "missing format",
        "wrong site",
        "duplicate resource",
        "wrong URL",
        "unknown ID",
    ],
)
def test_invalid_manifest_blocks(retirement_case, change):
    case = retirement_case
    release, layers = case.release, deepcopy(PERU)
    site = "prod"
    row = case.manifest["records"][0]
    if change == "wrong snapshot":
        release = replace(release, snapshot="b" * 64)
    elif change == "current layer":
        layers.append(PERU[0] | {"boundaryType": "ADM5"})
    elif change == "wrong package":
        row["package_id"] = str(UUID(int=999))
    elif change == "missing format":
        row["resources"].pop()
    elif change == "wrong site":
        site = "demo"
    elif change == "duplicate resource":
        row["resources"].append(row["resources"][0])
    elif change == "wrong URL":
        row["resources"][0]["url"] = "https://example.org/unrelated"
    else:
        row["resources"][0]["id"] = str(UUID(int=999))
    case.path.write_text(json.dumps(case.manifest))
    with pytest.raises(Blocked):
        load_retirements(case.path, site, release, layers, case.records)


def test_future_release_allows_only_already_retired_crosswalk_ids(
    monkeypatch, desired, existing, retirement_case
):
    case = retirement_case
    future = replace(case.release, version="9.1", snapshot="c" * 64)
    manifest = load_retirements(case.path, "prod", future, PERU, case.records)
    assert not manifest.active
    with pytest.raises(Blocked, match="unexpected removal"):
        plan_dataset(
            "PER",
            desired,
            Dataset(existing),
            manifest.for_country("PER"),
            manifest.active,
        )
    existing["resources"] = [
        r for r in existing["resources"] if r["id"] not in case.retired
    ]
    monkeypatch.setattr(
        Dataset,
        "read_from_hdx",
        lambda slug: Dataset(deepcopy(existing)) if slug == existing["name"] else None,
    )
    assert (
        verify_migration(case.records, {"PER": existing}, manifest)["PER"]["id"]
        == PACKAGE_ID
    )
    existing["resources"].pop()
    with pytest.raises(Blocked, match="inventoried resource IDs"):
        verify_migration(case.records, {"PER": existing}, manifest)


def test_prior_release_does_not_waive_crosswalk_ids(retirement_case):
    case = retirement_case
    manifest = load_retirements(case.path, "prod", RELEASE, PERU, case.records)
    assert not manifest.active
    assert manifest.for_country("PER") == {}


def test_checked_in_manifest_is_exact_complete_and_matches_crosswalk():
    path = Path(__file__).resolve().parents[1] / ".github"
    raw = json.loads((path / "hdx-gb90-retirements.json").read_text())
    release = Release(raw["target_version"], raw["target_snapshot"], "gb90", 0, 692)
    manifest = load_retirements(
        path / "hdx-gb90-retirements.json",
        "prod",
        release,
        [],
        load_inventory(path / "hdx-production-crosswalk.json", "prod"),
    )
    assert manifest.active
    assert len(manifest.records) == 13
    assert sum(map(len, manifest.records.values())) == 60


def test_production_retirement_needs_snapshot_approval(
    monkeypatch, caplog, configuration, existing, desired, retirement_case
):
    case = retirement_case
    hdx = FakeHDX(existing)
    hdx.setup_session_remoteckan = lambda: None
    hdx.remoteckan = lambda: SimpleNamespace(
        session=SimpleNamespace(hooks={"response": []})
    )

    class Config:
        create = staticmethod(lambda **options: None)
        read = staticmethod(lambda: configuration)

        def __new__(cls, **options):
            return hdx

    monkeypatch.setattr(connector, "Configuration", Config)
    configuration.update(url="layers", availability_url="catalog")
    # Use the real release-header and validation guards on a new numbered snapshot.
    layers = deepcopy(PERU)
    for layer in layers:
        for field in RESOURCE_FIELDS:
            layer[field] = layer[field].replace(SNAPSHOT, case.release.snapshot)
    monkeypatch.setattr(
        connector,
        "Download",
        lambda **options: ReleaseFeed(release=case.release, layers=layers),
    )
    monkeypatch.setattr(
        connector, "index_packages", lambda config: {"PER": deepcopy(hdx.package)}
    )
    monkeypatch.setattr(
        Dataset,
        "read_from_hdx",
        lambda identifier: (
            Dataset(deepcopy(hdx.package)) if identifier == existing["name"] else None
        ),
    )
    monkeypatch.setenv("HDX_SITE", "prod")
    monkeypatch.setenv("HDX_LEGACY_WRITER_OFF", "true")
    monkeypatch.setenv("HDX_KEY", "fixture-key")
    monkeypatch.delenv("HDX_RETIREMENT_SNAPSHOT_APPROVED", raising=False)
    args = SimpleNamespace(
        hdx_site="prod",
        write=True,
        inventory=None,
        crosswalk=case.inventory,
        retirements=case.path,
        only="PER",
        start="RESET",
    )
    caplog.set_level("INFO")
    with pytest.raises(SystemExit, match="1"):
        connector.run(args)
    assert hdx.writes == []
    assert "Planned explicit resource retirements=4" in caplog.text
    assert "requires explicit approval of the pinned target snapshot" in caplog.text
    monkeypatch.setenv("HDX_RETIREMENT_SNAPSHOT_APPROVED", case.release.snapshot)
    connector.run(args)
    assert hdx.writes == ["package_revise"]
    assert not set(case.retired) & {r["id"] for r in hdx.package["resources"]}
    monkeypatch.delenv("HDX_RETIREMENT_SNAPSHOT_APPROVED")
    connector.run(args)
    assert hdx.writes == ["package_revise"]


@pytest.mark.parametrize("bad_response", ["kept retired", "lost current"])
def test_retirement_verifies_exact_result(
    monkeypatch, desired, existing, retirement_case, bad_response
):
    case = retirement_case
    plan = plan_dataset("PER", desired, Dataset(existing), case.retired, True)
    revised = deepcopy(existing)
    if bad_response == "lost current":
        revised["resources"] = [
            r for r in revised["resources"] if r["id"] not in case.retired
        ][1:]
    monkeypatch.setattr(Dataset, "revise", lambda *args, **kwargs: Dataset(revised))
    with pytest.raises(Blocked, match="unexpected package or resource IDs"):
        apply_plan(plan, FakeHDX(existing))
