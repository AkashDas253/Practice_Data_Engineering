import argparse
import json

from .api import run


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Drop CSV or NDJSON files into a folder from a YAML config")
    parser.add_argument("--config", required=True, help="path to the YAML config")
    parser.add_argument("--seed", type=int, default=None, help="seed, used if the YAML has none")
    args = parser.parse_args(argv)

    result = run(args.config, args.seed)
    print(json.dumps(result))
    return 0 if result["status"] == "success" else 1


if __name__ == "__main__":
    raise SystemExit(main())
