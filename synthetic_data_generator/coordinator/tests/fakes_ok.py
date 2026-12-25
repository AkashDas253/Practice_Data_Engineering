def run(yaml_path: str, seed: int | None = None) -> dict:
    return {
        "status": "success",
        "rows": 7,
        "output": yaml_path + ".out",
        "seed": seed,
        "seconds": 0.0,
        "error": None,
    }
