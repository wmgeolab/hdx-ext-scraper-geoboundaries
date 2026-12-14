"""
CODS:
-----

Generates urls from the geoBoundaries website.

"""

import logging
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from hdx.data.dataset import Dataset
from hdx.data.hdxobject import HDXError
from hdx.data.resource import Resource
from hdx.location.country import Country
from hdx.utilities.dictandlist import dict_of_lists_add
from hdx.utilities.url import get_filename_from_url

logger = logging.getLogger(__name__)

OWNER_ORG = "8be95204-f453-4b66-a4f6-dbe84cb0bdee"
RESOURCE_FIELDS = (
    "gjDownloadURL",
    "tjDownloadURL",
    "simplifiedGeometryGeoJSON",
    "staticDownloadLink",
)
ISO3_PATTERN = re.compile(r"[A-Z]{3}")
LAYER_PATTERN = re.compile(r"ADM[0-5]")
READ_OPTIONS = {"timeout": 45, "headers": {"Cache-Control": "no-cache"}}


class Blocked(ValueError):
    """A validation failure that can be reported without exposing credentials."""


@dataclass(frozen=True)
class Release:
    version: str
    snapshot: str
    alias: str
    generation: int
    layer_count: int

    @property
    def label(self):
        return f"geoBoundaries gbOpen {self.version}"


def get_release(downloader, url):
    """Resolve the catalog's current entry to a numbered, published gbOpen release."""
    catalog = downloader.download_json(url, **READ_OPTIONS)
    release = catalog["currentRelease"]
    version, snapshot = release["version"], release["snapshotId"]
    alias = catalog["current"]
    numbered = [entry for entry in catalog["releases"] if entry["id"] == alias]
    availability = release["availability"]
    if (
        not isinstance(version, str)
        or not re.fullmatch(r"\d+\.\d+(?:\.\d+)?", version)
        or not isinstance(snapshot, str)
        or not re.fullmatch(r"[a-f0-9]{64}", snapshot)
        or not re.fullmatch(r"gb\d+", alias)
        or len(numbered) != 1
        or numbered[0]["version"] != version
        or numbered[0]["snapshotId"] != snapshot
        or numbered[0]["kind"] == "nightly"
        or release["kind"] == "nightly"
        or "gbOpen" not in availability["products"]
    ):
        raise Blocked("Catalog does not identify a consistent numbered gbOpen release")
    return Release(
        version, snapshot, alias, catalog["generation"], availability["metadataRecords"]
    )


def read_release_layers(downloader, configuration):
    availability_url = configuration["availability_url"]
    release = get_release(downloader, availability_url)
    layers = downloader.download_json(configuration["url"], **READ_OPTIONS)
    if (
        downloader.get_header("X-GB-Version") != release.alias
        or downloader.get_header("X-GB-Snapshot") != release.snapshot
        or not isinstance(layers, list)
        or not layers
        or len(layers) != release.layer_count
    ):
        raise Blocked(
            "Layer response disagrees with the catalog release, snapshot or count"
        )

    seen = set()
    for layer in layers:
        iso3, level = layer["boundaryISO"], layer["boundaryType"]
        if not ISO3_PATTERN.fullmatch(iso3) or not LAYER_PATTERN.fullmatch(level):
            raise Blocked("Release contains an invalid ISO3 or administrative level")
        if (iso3, level) in seen:
            raise Blocked(f"{iso3} {level}: duplicate layer")
        seen.add((iso3, level))
        prefix = f"/data/snapshots/{release.snapshot}/gbOpen/{iso3}/{level}/"
        for field in RESOURCE_FIELDS:
            url = urlsplit(layer[field])
            if (
                url.scheme != "https"
                or url.netloc != "www.geoboundaries.org"
                or not url.path.startswith(prefix)
                or not re.fullmatch(r"[a-zA-Z0-9_.-]+", url.path.removeprefix(prefix))
                or url.path.rsplit("/", 1)[-1] in {".", ".."}
                or url.query
                or url.fragment
            ):
                raise Blocked(
                    f"{iso3} {level}: {field} is not pinned to the catalog snapshot"
                )
    require_same_release(downloader, configuration, release)
    return release, layers


def require_same_release(downloader, configuration, release):
    if get_release(downloader, configuration["availability_url"]) != release:
        raise Blocked("Catalog changed during the run. Rerun against the new catalog")


def group_layers(layers):
    admin_boundaries = {}
    for boundaryinfo in layers:
        if boundaryinfo["worldBankIncomeGroup"] in (
            "High-income Countries",
            "No income group available",
        ):
            continue
        countryiso3 = boundaryinfo["boundaryISO"]
        dict_of_lists_add(admin_boundaries, countryiso3, boundaryinfo)
    return admin_boundaries


def get_name_url(url):
    return get_filename_from_url(url), url


def dataset_slug(iso3):
    return f"{iso3.lower()}-geoboundaries-subnational-administrative-boundaries"


def generate_dataset(countryiso3, admin_boundaries, release=None):
    if countryiso3 == "XKX":
        logger.info("XKX: skipped because the HDX country lookup is unsupported")
        return None, None, None, None
    countryname = Country.get_country_name_from_iso3(countryiso3, use_live=False)
    if not countryname:
        raise Blocked(f"{countryiso3}: country name lookup failed")
    title = f"{countryname} - geoBoundaries Subnational Administrative Boundaries"
    dataset = Dataset({"name": dataset_slug(countryiso3), "title": title})
    try:
        dataset.add_country_location(countryiso3, use_live=False)
    except HDXError:
        raise Blocked(f"{countryiso3}: HDX country location lookup failed") from None
    dataset.set_maintainer("0ec5ff66-dc01-4087-bb82-1d01f3b1c1ce")
    dataset.set_organization(OWNER_ORG)
    dataset.set_expected_update_frequency("As needed")
    dataset.add_tags(["administrative boundaries-divisions", "geodata", "gazetteer"])

    sources = []
    dataset_years = set()
    resource_names = []
    provenance = []

    def add_resource(admin_boundary, key, description, filetype="geojson"):
        name, url = get_name_url(admin_boundary[key])
        resource = Resource({"name": name, "url": url, "description": description})
        resource.set_format(filetype)
        resource_names.append(name)
        dataset.add_update_resource(resource)

    all_hdx = True
    boundarytypes = []
    for admin_boundary in sorted(admin_boundaries, key=lambda x: x["boundaryType"]):
        if "data.humdata.org" not in admin_boundary["boundarySourceURL"]:
            all_hdx = False
        dataset_years.update(
            re.findall(r"\d{4}", admin_boundary["boundaryYearRepresented"])
        )
        source = admin_boundary["boundarySource"]
        sources.append(source)
        boundarytype = admin_boundary["boundaryType"]
        year = admin_boundary["boundaryYearRepresented"]
        license_ = admin_boundary["boundaryLicense"]
        license_source = admin_boundary["licenseSource"]
        provenance.append(
            f"* **{boundarytype}**: source {source}; year represented {year}; "
            f"license {license_} ([license source]({license_source}))"
        )
        boundarytypes.append(boundarytype)
        level = f"administrative level {boundarytype[-1]} ({boundarytype})"
        details = f". Source: {source}. Year represented: {year}. License: {license_}."
        add_resource(
            admin_boundary,
            "simplifiedGeometryGeoJSON",
            f"Simplified GeoJSON {level} boundaries for {countryname}{details}",
        )
        add_resource(
            admin_boundary,
            "gjDownloadURL",
            f"GeoJSON {level} boundaries for {countryname}{details}",
        )
        add_resource(
            admin_boundary,
            "tjDownloadURL",
            f"TopoJSON {level} boundaries for {countryname}{details}",
            "topojson",
        )
        add_resource(
            admin_boundary,
            "staticDownloadLink",
            f"All formats (ZIP) {level} boundaries for {countryname}, including shapefile, GeoJSON and TopoJSON{details}",
            "shp",
        )
    if all_hdx:
        logger.info(
            f"Ignoring {countryname} as data for all admin levels comes from HDX!"
        )
        return None, None, None, None
    if boundarytypes == ["ADM0"]:
        dataset.set_subnational(False)
    else:
        dataset.set_subnational(True)
    dataset_years = sorted(dataset_years)
    dataset.set_time_period_year_range(dataset_years[0], dataset_years[-1])
    source_parts = {x.strip() for source in sources for x in source.split(",")}
    dataset["dataset_source"] = ", ".join(
        ["geoBoundaries", *sorted(source_parts - {"geoBoundaries"})]
    )
    dataset["license_other"] = (
        "Licenses vary by layer. "
        "See the dataset description for the license of each administrative level."
    )
    notes = (
        f"This dataset contains the following administrative boundaries: {', '.join(boundarytypes)}.  \n  \n"
        + (f"Release: {release}.  \n  \n" if release else "")
        + "Source, year and license by level:\n\n"
        + "\n".join(provenance)
    )
    return boundarytypes, dataset, resource_names, notes
