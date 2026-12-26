"""Отдельный каталог для каждого эксперимента. Без флага --live сеть отключена."""
import argparse
import time
import csv
import json
import os
from decimal import Decimal
from tempfile import TemporaryDirectory
from pathlib import Path

from evaluate import cases
from llm_client import BASE, MODELS, LIMIT, TIMEOUT, complete
from metrics import summarize
from pipeline import ACCEPTANCE_RULE, PROMPT, draft, run
from observability import connect, safe
from prepare import CACHE, prepare


def mock(payload):
    context = json.loads(payload["messages"][1]["content"])["context"]
    return {"model": payload["model"], "provider": "MOCK",
            "choices": [{"message": {"content": draft(context)}, "finish_reason": "stop"}]}


class Pacer:
    """Регулирует подачу новых обращений до включения таймера запуска."""
    def __init__(self, interval):
        self.interval = interval
        self.next_start = 0

    def wait(self):
        delay = self.next_start - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        self.next_start = time.monotonic() + self.interval


def benchmark(folder, inputs, send, cap, mock_mode, client=None, interval=0):
    folder.mkdir(parents=True, exist_ok=False)
    pacer = Pacer(interval)
    config = dict(acceptance_rule=ACCEPTANCE_RULE, interval_seconds=interval, retry_429_seconds=60,langfuse=client is not None, mock=mock_mode, gateway=BASE, models=MODELS, max_tokens=LIMIT,
                  timeout=TIMEOUT, attempts=2, prompt=PROMPT, cases=len(inputs),
                  max_call_usd=str(cap), planned_runs=len(inputs)*len(MODELS))
    (folder / "settings.json").write_text(json.dumps(config, ensure_ascii=False, indent=2),
                                          encoding="utf-8")
    remaining = Decimal("1")

    def reserve():
        nonlocal remaining
        if remaining < cap:
            return False
        remaining -= cap
        return True

    with (TemporaryDirectory(dir=folder) as tmp,
          (folder / "runs.csv").open("w", newline="", encoding="utf-8") as runs,
          (folder / "rejected.jsonl").open("x", encoding="utf-8") as rejects,
          (folder / "calls.jsonl").open("w", encoding="utf-8") as log):
        writer = None
        for case in inputs:
            for model in MODELS:
                if remaining < cap:
                    return "budget_stop"
                pacer.wait()
                row, calls = run(case, model, Path(tmp)/"missing.db", send, reserve,
                                 client=client, batch=folder.name, rate_wait=60,
                                 rejected=lambda item: print(json.dumps(item, ensure_ascii=False),
                                                             file=rejects, flush=True))
                if len(calls) > 1:
                    pacer.next_start = time.monotonic() + interval
                if writer is None:
                    writer = csv.DictWriter(runs, fieldnames=list(row))
                    writer.writeheader()
                for call in calls:
                    print(json.dumps(call, ensure_ascii=False), file=log, flush=True)
                writer.writerow(row)
                runs.flush()
                if any(c["cost_usd"] is not None and Decimal(str(c["cost_usd"])) > cap for c in calls):
                    return "cost_exceeds_bound"
                if row["status"] in {"http_401", "http_402", "http_403", "api_401", "api_402", "api_403"}:
                    return row["status"]
    return "complete"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("--langfuse", action="store_true")
    parser.add_argument("--live", choices=["pilot", "full"])
    parser.add_argument("--max-call-usd", type=Decimal)
    parser.add_argument("--pilot-dir", type=Path)
    args = parser.parse_args()
    if not args.name.isascii() or not args.name.replace("-", "").replace("_", "").isalnum():
        parser.error("Имя каталога должно состоять из букв, цифр, - или _")
    inputs = cases()
    cap = Decimal(0)
    if args.live:
        cap = args.max_call_usd
        if not cap or not cap.is_finite() or not 0 < cap <= 1 or not os.getenv("OPENAI_API_KEY"):
            parser.error("Нужны OPENAI_API_KEY и обоснованная верхняя граница --max-call-usd")
        if args.live == "pilot":
            inputs = inputs[:1]
        else:
            if not args.pilot_dir:
                parser.error("Укажите --pilot-dir после проверки трёх пробных вызовов")
            pilot = json.loads((args.pilot_dir / "settings.json").read_text(encoding="utf-8"))
            with (args.pilot_dir / "runs.csv").open(encoding="utf-8") as stream:
                rows = list(csv.DictReader(stream))
            if (pilot["mock"] or pilot["cases"] != 1 or pilot["prompt"] != PROMPT
                    or pilot["max_tokens"] != LIMIT or [r["model"] for r in rows] != list(MODELS)
                    or any(r["status"] != "ok" or r["solved"] != "1" or not r["total_tokens"] for r in rows)):
                parser.error("Проверьте результаты пилота и настройки")
            cap = max(cap, Decimal(pilot["max_call_usd"]))
        # Резервируем даже повторы и пилот с двумя попытками на каждую модель.
        if cap * (2 * len(MODELS) * (len(inputs) + int(args.live == "full"))) > 1:
            parser.error("Верхняя оценка выше 1 USD. Запуск отменён")
    prepare()
    folder = CACHE / "cp3" / (args.live or "mock") / args.name
    client = connect() if args.langfuse and args.live else None
    try:
        status = benchmark(folder, inputs, complete if args.live else mock, cap, not args.live, client,
                           interval=1.15 if args.live else 0)
    finally:
        safe(client, "flush")
    summarize(folder)
    print(folder, status)
    if status != "complete":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
