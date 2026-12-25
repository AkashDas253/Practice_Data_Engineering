import argparse
import json

from .api import run_directory, run_files
from .report import format_report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run synthetic data generators from YAML configs")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--configs-dir", help="folder holding <name>_<type>.yaml files")
    source.add_argument("--config", action="append", help="one YAML file, can be repeated")
    parser.add_argument("--seed", type=int, default=None, help="seed shared by every generator")
    parser.add_argument("--workers", type=int, default=None, help="parallel runs, default one per job")
    parser.add_argument("--json", action="store_true", help="print the summary as JSON")
    args = parser.parse_args(argv)

    try:
        if args.configs_dir:
            summary = run_directory(args.configs_dir, args.seed, args.workers)
        else:
            summary = run_files(args.config, args.seed, args.workers)
    except (OSError, ValueError) as error:
        print(f"{type(error).__name__}: {error}")
        return 2

    print(json.dumps(summary) if args.json else format_report(summary))
    if summary["total"] == 0:
        return 2
    return 0 if summary["status"] == "success" else 1


if __name__ == "__main__":
    raise SystemExit(main())
