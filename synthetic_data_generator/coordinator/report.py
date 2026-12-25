from pathlib import Path


def format_report(summary: dict) -> str:
    lines = [
        f"seed {summary['seed']} | {summary['total']} jobs | "
        f"{summary['succeeded']} succeeded | {summary['failed']} failed | {summary['seconds']}s"
    ]
    for result in summary["results"]:
        lines.append(_format_result(result))
    if summary["error"]:
        lines.append(summary["error"])
    return "\n".join(lines)


def _format_result(result: dict) -> str:
    status = "ok" if result["status"] == "success" else "FAIL"
    datatype = result["datatype"] or "-"
    name = Path(result["config"]).name
    head = f"{status:<5} {datatype:<15} {name:<36}"
    if result["status"] == "success":
        return f"{head} {result['rows']} rows  {result['seconds']}s  {result['output']}"
    return f"{head} {result['error']}"
