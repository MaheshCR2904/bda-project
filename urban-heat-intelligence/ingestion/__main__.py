"""Command-line interface for Phase 2 multi-source data ingestion."""

from __future__ import annotations

import argparse
import json
from typing import Sequence

from ingestion.manager import IngestionManager
from ingestion.reporting import build_ingestion_report, format_report_text


def build_parser() -> argparse.ArgumentParser:
    """Create the CLI argument parser for `python -m ingestion`."""
    parser = argparse.ArgumentParser(
        prog="python -m ingestion",
        description="Multi-source data ingestion CLI for Urban Heat Intelligence.",
    )
    action_group = parser.add_mutually_exclusive_group(required=True)
    action_group.add_argument(
        "--list-sources",
        action="store_true",
        help="List all configured ingestion sources and prerequisite readiness.",
    )
    action_group.add_argument(
        "--source",
        type=str,
        help="Run ingestion for a single source (e.g. openstreetmap, worldpop, landsat, modis, era5).",
    )
    action_group.add_argument(
        "--all",
        action="store_true",
        help="Run all enabled ingestion sources independently.",
    )
    action_group.add_argument(
        "--report",
        action="store_true",
        help="Generate and display the dataset inventory report from recorded metadata.",
    )

    parser.add_argument(
        "--city",
        type=str,
        default=None,
        help="Target city identifier from config/cities.yaml (defaults to configured default_city).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview planned requests and blockers without downloading or modifying files.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for `python -m ingestion`."""
    parser = build_parser()
    args = parser.parse_args(argv)
    manager = IngestionManager()

    if args.list_sources:
        sources = manager.list_available_sources(city_id=args.city)
        print("=" * 78)
        print("Configured Ingestion Sources")
        print("=" * 78)
        for src in sources:
            status = "READY" if src["ready_for_city"] else "BLOCKED"
            enabled = "enabled" if src["enabled"] else "disabled"
            print(f"- {src['source_name']:<14} [{enabled}] [{status}] -> {src['official_product']}")
            if src["blockers"]:
                for blocker in src["blockers"]:
                    print(f"    Blocker: {blocker}")
        print("=" * 78)
        return 0

    if args.source:
        try:
            records = manager.run_source(
                source_name=args.source,
                city_id=args.city,
                dry_run=args.dry_run,
            )
        except KeyError as exc:
            print(f"Error: {exc}")
            return 2

        if args.dry_run:
            report = build_ingestion_report(records=records, city_filter=args.city)
            print(json.dumps(report, indent=2))
            return 0

        report = manager.generate_report(city_id=args.city, save=True)
        print(format_report_text(report))
        return 0

    if args.all:
        report = manager.run_all(city_id=args.city, dry_run=args.dry_run)
        if args.dry_run:
            print(json.dumps(report, indent=2))
        else:
            print(format_report_text(report))
        return 0

    if args.report:
        report = manager.generate_report(city_id=args.city, save=not args.dry_run)
        print(format_report_text(report))
        return 0

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
