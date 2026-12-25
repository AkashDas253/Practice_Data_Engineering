import argparse
import json
import sys

from .api import run


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Serve a stream of JSON events over HTTP from a YAML config")
    parser.add_argument("--config", required=True, help="path to the YAML config")
    parser.add_argument("--seed", type=int, default=None, help="seed, used if the YAML has none")
    args = parser.parse_args(argv)

    result = run(args.config, args.seed)
    print(json.dumps(result), file=sys.stderr)
    return 0 if result["status"] == "success" else 1


if __name__ == "__main__":
    raise SystemExit(main())
