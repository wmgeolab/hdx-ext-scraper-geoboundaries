from pathlib import Path

import pytest
from hdx.api.configuration import Configuration
from hdx.api.locations import Locations
from hdx.data.resource import Resource
from hdx.data.vocabulary import Vocabulary
from hdx.location.country import Country


@pytest.fixture
def configuration(monkeypatch):
    monkeypatch.setattr(Configuration, "_configuration", None)
    Configuration._create(
        user_agent="hdx-ext-scraper-geoboundaries",
        hdx_site="prod",
        hdx_read_only=True,
        hdx_config_dict={"hdx_site": "prod"},
        project_config_yaml=Path(__file__).parent / "config/project_configuration.yaml",
    )
    monkeypatch.setattr(Locations, "_validlocations", None)
    Locations.set_validlocations(
        [{"name": name.lower(), "title": name} for name in ("AFG", "PER")]
    )
    Country.countriesdata(use_live=False)
    tags = ("administrative boundaries-divisions", "geodata", "gazetteer")
    monkeypatch.setattr(
        Vocabulary, "_tags_dict", {tag: {"Action to Take": "ok"} for tag in tags}
    )
    monkeypatch.setattr(
        Vocabulary,
        "_approved_vocabulary",
        {
            "tags": [{"name": tag} for tag in tags],
            "id": "4e61d464-4943-4e97-973a-84673c1aaa87",
            "name": "approved",
        },
    )
    monkeypatch.setattr(
        Resource, "_formats_dict", {fmt: fmt for fmt in ("geojson", "shp", "topojson")}
    )
    return Configuration.read()
