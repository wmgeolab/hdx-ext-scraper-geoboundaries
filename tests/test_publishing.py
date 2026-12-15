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
