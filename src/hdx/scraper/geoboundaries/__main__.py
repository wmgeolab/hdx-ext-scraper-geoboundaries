"""Check the current numbered gbOpen release and optionally publish the HDX plan."""

import argparse
import logging
import re
from collections import Counter
from os import environ
from pathlib import Path

from ckanapi.errors import ValidationError
from hdx.api.configuration import Configuration
from hdx.data.dataset import Dataset
from hdx.utilities.downloader import Download
from slugify import slugify

from hdx.scraper.geoboundaries._version import __version__
from hdx.scraper.geoboundaries.pipeline import (
    ISO3_PATTERN,
    Blocked,
    generate_dataset,
    group_layers,
    read_release_layers,
    require_same_release,
)
from hdx.scraper.geoboundaries.publishing import (
    LEGACY_PREFIX,
    SCRIPT,
    Plan,
    apply_plan,
    index_packages,
    load_inventory,
    plan_dataset,
    save_inventory,
    show_new,
    verify_migration,
)
from hdx.scraper.geoboundaries.retirements import load_retirements

logger = logging.getLogger(__name__)
CONFIG = Path(__file__).parent / "config"
ACTIONS = ("create", "update", "skip", "failure")
VALIDATION_FIELDS = {
    "caveats",
    "dataset_date",
    "dataset_source",
    "data_update_frequency",
    "filter",
    "groups",
    "id",
    "license_id",
    "license_other",
    "maintainer",
    "match",
    "metadata_modified",
    "methodology",
    "methodology_other",
    "name",
    "notes",
    "owner_org",
    "private",
    "resources",
    "subnational",
    "tags",
    "title",
    "update",
    "updated_by_script",
}


def log_writer_http_status(response, **kwargs):
    if not response.ok:
        logger.error("HDX writer HTTP status %d", response.status_code)


def log_failure(subject, error):
    if isinstance(error, Blocked):
        logger.error("%s: %s", subject, error)
        return

    cause = error.__cause__ or error
    logger.error("%s failed (%s)", subject, type(cause).__name__)
    if isinstance(cause, ValidationError):
        errors = cause.error_dict
        fields = VALIDATION_FIELDS.intersection(errors)
        if any(key.startswith("update__resources__") for key in errors):
            fields.add("resource patch")
        if fields:
            logger.error("HDX validation fields: %s", ", ".join(sorted(fields)))
        mismatch = errors.get("match")
        if isinstance(mismatch, list):
            paths = {
                path.partition("__")[0] for path in mismatch if isinstance(path, str)
            }
            if fields := paths.intersection(VALIDATION_FIELDS):
                logger.error("HDX stale match fields: %s", ", ".join(sorted(fields)))


def build_plan(
    layers, release, indexed, verified, only="", start="RESET", retirements=None
):
    grouped = group_layers(layers)
    all_iso3 = sorted({layer["boundaryISO"] for layer in layers})
    if only and only not in all_iso3:
        raise Blocked(f"{only}: not found in the current numbered release")
    if verified is not None and set(verified) - set(all_iso3):
        raise Blocked(
            "A migrated package's country is missing from the current release"
        )
    for iso3 in all_iso3:
        if (only and iso3 != only) or (start != "RESET" and iso3 < start):
            continue
        if iso3 not in grouped:
            yield Plan(iso3, "skip", "outside the connector's income-group scope")
            continue
        _, desired, _, provenance = generate_dataset(iso3, grouped[iso3], release.label)
        if desired is None:
            yield Plan(
                iso3,
                "skip",
                "unsupported HDX country lookup"
                if iso3 == "XKX"
                else "all levels sourced from HDX",
            )
            continue
        desired.update_from_yaml(CONFIG / "hdx_dataset_static.yaml")
        desired["notes"] = f"{provenance}  \n  \n{desired['notes'].strip()}"
        candidate = indexed.get(iso3)
        if (
            verified is None
            and candidate
            and candidate["name"].startswith(LEGACY_PREFIX)
        ):
            # Preview the update against the old package while HDX is preparing the rename.
            existing = Dataset(candidate)
        elif verified is not None and iso3 in verified:
            existing = verified[iso3]
        else:
            existing = show_new(iso3)
            if candidate and (existing is None or existing["id"] != candidate["id"]):
                raise Blocked(f"{iso3}: the new slug lookup disagrees with HDX search")
            # Subsequent releases can include packages created after the crosswalk.
            if (
                existing is not None
                and verified is not None
                and not re.match(
                    rf"^HDXPythonLibrary/[^ ]+-{re.escape(SCRIPT)} \(",
                    existing.get("updated_by_script") or "",
                )
            ):
                raise Blocked(
                    f"{iso3}: new slug has no verified migration or connector identity"
                )
            if existing is None:
                country_name = desired["title"].split(" - geoBoundaries ", 1)[0]
                if (
                    Dataset.read_from_hdx(slugify(f"{LEGACY_PREFIX}{country_name}"))
                    is not None
                ):
                    raise Blocked(f"{iso3}: legacy slug still exists")
        yield plan_dataset(
            iso3,
            desired,
            existing,
            retirements.for_country(iso3) if retirements else None,
            retirements.active if retirements else False,
        )


def run(args):
    config_options = {
        "user_agent": SCRIPT,
        "hdx_site": args.hdx_site,
        "hdx_config_dict": {"hdx_site": args.hdx_site},
        "project_config_yaml": CONFIG / "project_configuration.yaml",
    }
    Configuration.create(hdx_read_only=True, **config_options)
    configuration = Configuration.read()
    configuration.remoteckan().get_only = True
    writer = None
    if args.write:
        if args.hdx_site != "prod" or environ.get("HDX_SITE") != "prod":
            raise Blocked("Writes require the explicit production target HDX_SITE=prod")
        if environ.get("HDX_LEGACY_WRITER_OFF") != "true":
            raise Blocked("The legacy writer shutdown has not been confirmed")
        key = environ.get("HDX_KEY")
        if not key or not args.crosswalk:
            raise Blocked(
                "Writes require HDX_KEY and the approved production crosswalk"
            )
        writer = Configuration(hdx_key_prod=key, hdx_read_only=False, **config_options)
        writer.setup_session_remoteckan()
        writer.remoteckan().session.hooks["response"].append(log_writer_http_status)

    planned = Counter()
    actual = Counter()
    action_started = False
    subject = "preflight"
    try:
        with Download(
            use_env=False, full_agent=configuration.get_user_agent()
        ) as downloader:
            release, layers = read_release_layers(downloader, configuration)
            logger.info("%s, snapshot %s", release.label, release.snapshot)
            indexed = index_packages(configuration)
            if args.inventory:
                count = save_inventory(args.inventory, args.hdx_site, release, indexed)
                logger.info("Recorded %d legacy packages and their resource IDs", count)
                return

            verified = None
            retirements = None
            retirement_path = getattr(args, "retirements", None)
            if args.crosswalk:
                records = load_inventory(args.crosswalk, args.hdx_site)
                if retirement_path:
                    retirements = load_retirements(
                        retirement_path, args.hdx_site, release, layers, records
                    )
                verified = verify_migration(records, indexed, retirements)
                logger.info(
                    "Verified %d migrated package UUIDs and their resource IDs",
                    len(verified),
                )
            elif retirement_path:
                raise Blocked(
                    "Retirement manifest requires the verified production crosswalk"
                )
            if writer and args.only and args.only not in verified:
                raise Blocked(
                    "A production pilot requires an existing, verified migrated package"
                )

            plans = []
            for plan in build_plan(
                layers, release, indexed, verified, args.only, args.start, retirements
            ):
                plans.append(plan)
                planned[plan.action] += 1
                logger.info("PLAN %s %s (%s)", plan.action, plan.iso3, plan.detail)

            require_same_release(downloader, configuration, release)
            retirement_count = sum(len(plan.retired_ids) for plan in plans)
            logger.info("Planned explicit resource retirements=%d", retirement_count)
            if (
                writer
                and retirement_count
                and environ.get("HDX_RETIREMENT_SNAPSHOT_APPROVED") != release.snapshot
            ):
                raise Blocked(
                    "Production retirement requires explicit approval of the pinned target snapshot"
                )
            for plan in plans:
                subject = plan.iso3
                if plan.action == "skip":
                    actual["skip"] += 1
                elif writer:
                    action_started = True
                    apply_plan(plan, writer)
                    actual[plan.action] += 1
                    action_started = False
                    logger.info("ACTUAL %s %s", plan.action, plan.iso3)
    except Exception as error:  # noqa: BLE001 - avoid emitting dependency errors with request details
        actual["failure"] += 1
        if not action_started:
            planned["failure"] += 1
        if action_started:
            logger.error(
                "Write outcome for %s is unconfirmed. Reconcile its HDX state before retrying",
                subject,
            )
        log_failure(subject, error)
        raise SystemExit(1) from None
    finally:
        for label, counts in (("Planned", planned), ("Actual", actual)):
            logger.info(
                "%s %s", label, ", ".join(f"{key}={counts[key]}" for key in ACTIONS)
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--hdx-site",
        choices=("demo", "stage", "prod"),
        default=environ.get("HDX_SITE", "demo"),
    )
    parser.add_argument("--only", type=str.upper, default="", metavar="ISO3")
    parser.add_argument("--start", type=str.upper, default="RESET", metavar="ISO3")
    parser.add_argument(
        "--inventory",
        type=Path,
        help="Save a new read-only pre-rename inventory to this path",
    )
    parser.add_argument(
        "--crosswalk",
        type=Path,
        help="Verify the saved pre-rename inventory before planning",
    )
    parser.add_argument(
        "--retirements",
        type=Path,
        help="Explicit checked-in release-bound historical resource retirement manifest",
    )
    parser.add_argument(
        "--write", action="store_true", help="Apply a verified plan to HDX production"
    )
    args = parser.parse_args()
    if args.hdx_site not in {"demo", "stage", "prod"}:
        parser.error("HDX_SITE must be demo, stage or prod")
    if (args.only and not ISO3_PATTERN.fullmatch(args.only)) or (
        args.start != "RESET" and not ISO3_PATTERN.fullmatch(args.start)
    ):
        parser.error("Country selectors must be three-letter ISO3 codes")
    if args.inventory and (
        args.crosswalk
        or args.retirements
        or args.write
        or args.only
        or args.start != "RESET"
    ):
        parser.error("--inventory captures the complete site before migration")
    if args.retirements and (not args.crosswalk or args.hdx_site != "prod"):
        parser.error("Retirements require the production crosswalk")
    if args.write and args.start != "RESET":
        parser.error("--start is read-only")
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    logger.info(
        "%s %s (%s, %s)",
        SCRIPT,
        __version__,
        args.hdx_site,
        "write" if args.write else "read-only",
    )
    try:
        run(args)
    except Blocked as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
