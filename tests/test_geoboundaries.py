#!/usr/bin/python
"""
Unit tests for cods.

"""

from os.path import join

from hdx.utilities.loader import load_json

from hdx.scraper.geoboundaries.pipeline import (
    generate_dataset,
    group_layers,
)

alljson = load_json(join("tests", "fixtures", "apiinput.json"))


class TestGeoBoundaries:
    def test_group_layers(self):
        assert group_layers(alljson) == {"AFG": alljson}

    def test_generate_dataset(self, configuration):
        boundarytypes, dataset, resource_names, notes = generate_dataset(
            "AFG", alljson, "geoBoundaries gbOpen 8.0"
        )
        assert boundarytypes == ["ADM0", "ADM1", "ADM2"]
        assert dataset == {
            "name": "afg-geoboundaries-subnational-administrative-boundaries",
            "title": "Afghanistan - geoBoundaries Subnational Administrative Boundaries",
            "groups": [{"name": "afg"}],
            "maintainer": "0ec5ff66-dc01-4087-bb82-1d01f3b1c1ce",
            "owner_org": "8be95204-f453-4b66-a4f6-dbe84cb0bdee",
            "data_update_frequency": "-2",
            "subnational": "1",
            "tags": [
                {
                    "name": "administrative boundaries-divisions",
                    "vocabulary_id": "4e61d464-4943-4e97-973a-84673c1aaa87",
                },
                {
                    "name": "geodata",
                    "vocabulary_id": "4e61d464-4943-4e97-973a-84673c1aaa87",
                },
                {
                    "name": "gazetteer",
                    "vocabulary_id": "4e61d464-4943-4e97-973a-84673c1aaa87",
                },
            ],
            "dataset_date": "[2007-01-01T00:00:00 TO 2014-12-31T23:59:59]",
            "license_other": "Licenses vary by layer. See the dataset description for the license of each administrative level.",
            "dataset_source": "geoBoundaries, Afghanistan Information Management Services, ArcGIS Hub, Esri Disaster Response Program, Wikimedia",
        }
        assert resource_names == [
            "geoBoundaries-AFG-ADM0_simplified.geojson",
            "geoBoundaries-AFG-ADM0.geojson",
            "geoBoundaries-AFG-ADM0.topojson",
            "geoBoundaries-AFG-ADM0-all.zip",
            "geoBoundaries-AFG-ADM1_simplified.geojson",
            "geoBoundaries-AFG-ADM1.geojson",
            "geoBoundaries-AFG-ADM1.topojson",
            "geoBoundaries-AFG-ADM1-all.zip",
            "geoBoundaries-AFG-ADM2_simplified.geojson",
            "geoBoundaries-AFG-ADM2.geojson",
            "geoBoundaries-AFG-ADM2.topojson",
            "geoBoundaries-AFG-ADM2-all.zip",
        ]
        assert "8.0" in notes
        assert "**ADM0**: source ArcGIS Hub; year represented 2014;" in notes
        assert (
            "**ADM2**: source Afghanistan Information Management Services, Esri Disaster Response Program; year represented 2014;"
            in notes
        )
        assert (
            "* **ADM1**: source Wikimedia, geoBoundaries; year represented 2007; license Public Domain ("
            in notes
        )
        assert "|" not in notes
        resources = dataset.get_resources()
        assert all("/data/current/" not in r["url"] for r in resources)
        assert resources == [
            {
                "description": "Simplified GeoJSON administrative level 0 (ADM0) boundaries for Afghanistan. Source: ArcGIS Hub. Year represented: 2014. License: Public Domain.",
                "format": "geojson",
                "name": "geoBoundaries-AFG-ADM0_simplified.geojson",
                "url": "https://www.geoboundaries.org/data/snapshots/1c423398df24ddf6e730b116567d2181c9782778d0459c3f3b76ca2f9f12b6bc/gbOpen/AFG/ADM0/geoBoundaries-AFG-ADM0_simplified.geojson",
            },
            {
                "description": "GeoJSON administrative level 0 (ADM0) boundaries for Afghanistan. Source: ArcGIS Hub. Year represented: 2014. License: Public Domain.",
                "format": "geojson",
                "name": "geoBoundaries-AFG-ADM0.geojson",
                "url": "https://www.geoboundaries.org/data/snapshots/1c423398df24ddf6e730b116567d2181c9782778d0459c3f3b76ca2f9f12b6bc/gbOpen/AFG/ADM0/geoBoundaries-AFG-ADM0.geojson",
            },
            {
                "description": "TopoJSON administrative level 0 (ADM0) boundaries for Afghanistan. Source: ArcGIS Hub. Year represented: 2014. License: Public Domain.",
                "format": "topojson",
                "name": "geoBoundaries-AFG-ADM0.topojson",
                "url": "https://www.geoboundaries.org/data/snapshots/1c423398df24ddf6e730b116567d2181c9782778d0459c3f3b76ca2f9f12b6bc/gbOpen/AFG/ADM0/geoBoundaries-AFG-ADM0.topojson",
            },
            {
                "description": "All formats (ZIP) administrative level 0 (ADM0) boundaries for Afghanistan, including shapefile, GeoJSON and TopoJSON. Source: ArcGIS Hub. Year represented: 2014. License: Public Domain.",
                "format": "shp",
                "name": "geoBoundaries-AFG-ADM0-all.zip",
                "url": "https://www.geoboundaries.org/data/snapshots/1c423398df24ddf6e730b116567d2181c9782778d0459c3f3b76ca2f9f12b6bc/gbOpen/AFG/ADM0/geoBoundaries-AFG-ADM0-all.zip",
            },
            {
                "description": "Simplified GeoJSON administrative level 1 (ADM1) boundaries for Afghanistan. Source: Wikimedia, geoBoundaries. Year represented: 2007. License: Public Domain.",
                "format": "geojson",
                "name": "geoBoundaries-AFG-ADM1_simplified.geojson",
                "url": "https://www.geoboundaries.org/data/snapshots/1c423398df24ddf6e730b116567d2181c9782778d0459c3f3b76ca2f9f12b6bc/gbOpen/AFG/ADM1/geoBoundaries-AFG-ADM1_simplified.geojson",
            },
            {
                "description": "GeoJSON administrative level 1 (ADM1) boundaries for Afghanistan. Source: Wikimedia, geoBoundaries. Year represented: 2007. License: Public Domain.",
                "format": "geojson",
                "name": "geoBoundaries-AFG-ADM1.geojson",
                "url": "https://www.geoboundaries.org/data/snapshots/1c423398df24ddf6e730b116567d2181c9782778d0459c3f3b76ca2f9f12b6bc/gbOpen/AFG/ADM1/geoBoundaries-AFG-ADM1.geojson",
            },
            {
                "description": "TopoJSON administrative level 1 (ADM1) boundaries for Afghanistan. Source: Wikimedia, geoBoundaries. Year represented: 2007. License: Public Domain.",
                "format": "topojson",
                "name": "geoBoundaries-AFG-ADM1.topojson",
                "url": "https://www.geoboundaries.org/data/snapshots/1c423398df24ddf6e730b116567d2181c9782778d0459c3f3b76ca2f9f12b6bc/gbOpen/AFG/ADM1/geoBoundaries-AFG-ADM1.topojson",
            },
            {
                "description": "All formats (ZIP) administrative level 1 (ADM1) boundaries for Afghanistan, including shapefile, GeoJSON and TopoJSON. Source: Wikimedia, geoBoundaries. Year represented: 2007. License: Public Domain.",
                "format": "shp",
                "name": "geoBoundaries-AFG-ADM1-all.zip",
                "url": "https://www.geoboundaries.org/data/snapshots/1c423398df24ddf6e730b116567d2181c9782778d0459c3f3b76ca2f9f12b6bc/gbOpen/AFG/ADM1/geoBoundaries-AFG-ADM1-all.zip",
            },
            {
                "description": "Simplified GeoJSON administrative level 2 (ADM2) boundaries for Afghanistan. Source: Afghanistan Information Management Services, Esri Disaster Response Program. Year represented: 2014. License: Public Domain.",
                "format": "geojson",
                "name": "geoBoundaries-AFG-ADM2_simplified.geojson",
                "url": "https://www.geoboundaries.org/data/snapshots/1c423398df24ddf6e730b116567d2181c9782778d0459c3f3b76ca2f9f12b6bc/gbOpen/AFG/ADM2/geoBoundaries-AFG-ADM2_simplified.geojson",
            },
            {
                "description": "GeoJSON administrative level 2 (ADM2) boundaries for Afghanistan. Source: Afghanistan Information Management Services, Esri Disaster Response Program. Year represented: 2014. License: Public Domain.",
                "format": "geojson",
                "name": "geoBoundaries-AFG-ADM2.geojson",
                "url": "https://www.geoboundaries.org/data/snapshots/1c423398df24ddf6e730b116567d2181c9782778d0459c3f3b76ca2f9f12b6bc/gbOpen/AFG/ADM2/geoBoundaries-AFG-ADM2.geojson",
            },
            {
                "description": "TopoJSON administrative level 2 (ADM2) boundaries for Afghanistan. Source: Afghanistan Information Management Services, Esri Disaster Response Program. Year represented: 2014. License: Public Domain.",
                "format": "topojson",
                "name": "geoBoundaries-AFG-ADM2.topojson",
                "url": "https://www.geoboundaries.org/data/snapshots/1c423398df24ddf6e730b116567d2181c9782778d0459c3f3b76ca2f9f12b6bc/gbOpen/AFG/ADM2/geoBoundaries-AFG-ADM2.topojson",
            },
            {
                "description": "All formats (ZIP) administrative level 2 (ADM2) boundaries for Afghanistan, including shapefile, GeoJSON and TopoJSON. Source: Afghanistan Information Management Services, Esri Disaster Response Program. Year represented: 2014. License: Public Domain.",
                "format": "shp",
                "name": "geoBoundaries-AFG-ADM2-all.zip",
                "url": "https://www.geoboundaries.org/data/snapshots/1c423398df24ddf6e730b116567d2181c9782778d0459c3f3b76ca2f9f12b6bc/gbOpen/AFG/ADM2/geoBoundaries-AFG-ADM2-all.zip",
            },
        ]
