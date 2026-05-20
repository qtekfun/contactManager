"""CLI entrypoint and FastAPI app launcher."""

from __future__ import annotations

import argparse
import threading
import webbrowser
from pathlib import Path

import tomllib
import uvicorn

from contactflow.api.routes import app
from contactflow.enricher import enrich_from_linkedin
from contactflow.exporter import export_log, export_vcf
from contactflow.merger import run_auto_merge
from contactflow.normaliser import normalise_all
from contactflow.parser import load_vcf_files
from contactflow.scorer import find_candidate_pairs


def _config_path() -> Path:
    return Path(__file__).resolve().parents[1] / "config.toml"


def _load_config() -> dict:
    path = _config_path()
    if not path.exists():
        return {
            "scoring": {"auto_merge_threshold": 0.90, "review_threshold": 0.65},
            "enrichment": {"linkedin_csv_path": ""},
            "export": {"output_path": "contacts_clean.vcf", "log_path": "merge_log.json"},
        }
    with path.open("rb") as handle:
        return tomllib.load(handle)


def serve() -> None:
    threading.Timer(1.0, lambda: webbrowser.open("http://localhost:8743")).start()
    uvicorn.run(app, host="127.0.0.1", port=8743)


def run_headless(input_files: list[str], output_file: str) -> None:
    config = _load_config()
    scoring = config.get("scoring", {})
    enrichment = config.get("enrichment", {})
    export_cfg = config.get("export", {})

    auto_threshold = float(scoring.get("auto_merge_threshold", 0.90))
    review_threshold = float(scoring.get("review_threshold", 0.65))
    linkedin_csv = str(enrichment.get("linkedin_csv_path", "") or "").strip()

    contacts = load_vcf_files([Path(p) for p in input_files])
    contacts = normalise_all(contacts)
    if linkedin_csv:
        contacts = enrich_from_linkedin(contacts, Path(linkedin_csv))

    pairs = find_candidate_pairs(
        contacts,
        thresholds={
            "auto_merge_threshold": auto_threshold,
            "review_threshold": review_threshold,
        },
    )
    merged_contacts, logs = run_auto_merge(contacts, pairs, threshold=auto_threshold)

    output_path = Path(output_file)
    log_path = Path(str(export_cfg.get("log_path", "merge_log.json")))
    export_vcf(merged_contacts, output_path)
    export_log(logs, log_path)

    print(f"Exported {len(merged_contacts)} contact(s) to {output_path}")
    print(f"Wrote merge log with {len(logs)} entry(ies) to {log_path}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="contactflow", description="ContactFlow utility")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("serve", help="Start local web server and open browser")

    run_cmd = sub.add_parser("run", help="Headless mode (auto-merge only)")
    run_cmd.add_argument("--input", nargs="+", required=True, help="Input .vcf file paths")
    run_cmd.add_argument("--output", required=True, help="Output .vcf file path")
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    if args.command == "serve":
        serve()
        return
    if args.command == "run":
        run_headless(args.input, args.output)
        return
    parser.error("Unknown command")


if __name__ == "__main__":
    main()
