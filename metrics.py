"""Пересчёт по журналам без API."""
import csv
import json
from pathlib import Path
from statistics import quantiles


def write_csv(path, rows):
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def rejection_reason(expected, received):
    """Диагностика для синтетических примеров. Не влияет на solved."""
    if expected.endswith(".") and received == expected[:-1]:
        return "missing_final_period"
    return "other_difference"


def summarize(folder):
    with (folder / "runs.csv").open(encoding="utf-8", newline="") as stream:
        runs = list(csv.DictReader(stream))
    calls = [json.loads(line) for line in (folder / "calls.jsonl").read_text(encoding="utf-8").splitlines()]
    path = folder / "rejected.jsonl"
    reasons = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            item = json.loads(line)
            reasons[item["run_id"]] = rejection_reason(item["expected"], item["received"])
    # Разделяем сбои API, отклонённые черновики и неполные измерения.
    with (folder / "issues.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["run_id", "trace_id", "status", "calls", "issue", "missing"])
        for row in runs:
            missing = [k for k in ("input_tokens", "output_tokens", "cost_usd") if not row[k]]
            if row["status"] != "ok":
                issue = "api_error"
            elif row["solved"] == "0":
                issue = "draft_rejected" if row["action"] == "reject" else "unexpected_context"
            elif int(row["calls"]) > 1:
                issue = "recovered"
            elif missing:
                issue = "incomplete"
            else:
                continue
            if issue == "draft_rejected":
                issue = reasons.get(row["run_id"], issue)
            writer.writerow([row["run_id"], row["trace_id"], row["status"], row["calls"],
                             issue, "|".join(missing)])
    result, totals = [], []
    for model in dict.fromkeys(r["model"] for r in runs):
        group = [r for r in runs if r["model"] == model]
        attempts = [c for c in calls if c["model"] == model]
        totals.append(dict(model=model, runs=len(group), calls=len(attempts),
                           errors=sum(r["status"] != "ok" for r in group),
                           failed_attempts=sum(c["status"] != "ok" for c in attempts),
                           solved=sum(int(r["solved"]) for r in group),
                           automated=sum(int(r["automated"]) for r in group),
                           missing_cost=sum(not r["cost_usd"] for r in group)))
        for key in ("seconds", "input_tokens", "output_tokens", "total_tokens"):
            values = [float(r[key]) for r in group if r[key] != ""]
            points = quantiles(values, n=100, method="inclusive") if len(values) > 1 else None
            result.append(dict(model=model, metric=key, n=len(values), missing=len(group)-len(values),
                               **{f"p{p}": points[p-1] if points else None for p in (50, 90, 95)}))
    write_csv(folder / "quantiles.csv", result)
    write_csv(folder / "summary.csv", totals)


if __name__ == "__main__":
    import sys
    summarize(Path(sys.argv[1]))

