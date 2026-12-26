import csv
import json
import sys
from decimal import Decimal
from urllib.error import HTTPError

import pytest

import benchmark
import pipeline
from evaluate import cases
from metrics import summarize
from prepare import prepare


@pytest.fixture(scope="module", autouse=True)
def data():
    prepare()


def rows(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def test_offline_suite(tmp_path):
    folder = tmp_path / "experiment"
    assert benchmark.benchmark(folder, cases(), benchmark.mock, Decimal(0), True) == "complete"
    summarize(folder)
    runs = rows(folder / "runs.csv")
    assert len({r["run_id"] for r in runs}) == 150
    assert len(rows(folder / "quantiles.csv")) == 12
    assert all(r["automated"] == "29" and r["solved"] == "50"
               for r in rows(folder / "summary.csv"))
    assert all(not r["cost_usd"] and not r["total_tokens"] for r in runs)
    with pytest.raises(FileExistsError):
        benchmark.benchmark(folder, [], benchmark.mock, Decimal(0), True)


def test_wrong_customer(tmp_path):
    case = next(c for c in cases() if c["id"] == "C4")

    def leak(payload):
        message = json.loads(payload["messages"][1]["content"])
        assert message == {"text": case["text"], "context": {"handoff": True, "records": []}}
        data = benchmark.mock(payload)
        data["choices"][0]["message"]["content"] = "Заказ №1002. Статус: Отправлен."
        return data

    row, _ = pipeline.run(case, "test", tmp_path/"missing", leak, lambda: True)
    assert row["status"] == "ok" and not row["solved"] and not row["draft"]


def test_retry_and_missing_usage(tmp_path, monkeypatch):
    clock = [0]
    monkeypatch.setattr(pipeline.time, "perf_counter", lambda: clock[0])

    def advance(t):
        clock[0] += t

    def send(payload):
        advance(2)
        if clock[0] == 2:
            raise HTTPError("test", 429, "busy", {}, None)
        data = benchmark.mock(payload)
        data["usage"] = {"prompt_tokens": 10, "completion_tokens": 5, "cost": 0.001}
        return data

    row, log = pipeline.run(cases()[0], "test", tmp_path/"missing", send, lambda: True, advance)
    assert row["seconds"] == 5 and row["solved"] and row["calls"] == 2
    assert row["total_tokens"] is None and row["cost_usd"] is None
    assert log[0]["status"] == "http_429" and log[1]["input_tokens"] == 10


def test_totals_before_quantiles(tmp_path):
    folder = tmp_path / "measured"

    def send(payload):
        data = benchmark.mock(payload)
        first = "1005" in payload["messages"][1]["content"]
        data["usage"] = dict(prompt_tokens=10 if first else 20,
                             completion_tokens=20 if first else 10, cost=0.001)
        return data

    benchmark.benchmark(folder, cases()[:2], send, Decimal("0.002"), False)
    summarize(folder)
    quantiles = rows(folder / "quantiles.csv")
    assert float(quantiles[1]["p95"]) == 19.5
    assert float(quantiles[3]["p95"]) == 30
    assert all(float(r["cost_usd"]) == 0.001 for r in rows(folder / "runs.csv"))


def test_budget_blocks_network(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "fake")
    monkeypatch.setattr(benchmark, "complete", lambda _: pytest.fail("network"))
    monkeypatch.setattr(sys, "argv", ["benchmark.py", "test", "--live", "pilot",
                                     "--max-call-usd", "0.5"])
    with pytest.raises(SystemExit, match="2"):
        benchmark.main()



def test_billed_retry(tmp_path):
    def send(payload):
        response = benchmark.mock(payload)
        if not sent:
            response = {"error": {"code": 503}}
        sent.append(True)
        response["usage"] = dict(prompt_tokens=7, completion_tokens=1, cost=0.001)
        return response

    sent = []
    row, log = pipeline.run(cases()[0], "test", tmp_path/"missing", send, lambda: True, lambda _: None)
    assert log[0]["status"] == "api_503"
    assert row["total_tokens"] == 16 and row["cost_usd"] == 0.002


def test_langfuse_metrics_and_privacy(tmp_path):
    from unittest.mock import MagicMock
    client = MagicMock()
    root = client.start_observation.return_value
    root.trace_id = "test-trace"
    search, generation, check = MagicMock(), MagicMock(), MagicMock()
    root.start_observation.side_effect = [search, generation, check]

    def send(payload):
        response = benchmark.mock(payload)
        response["usage"] = dict(prompt_tokens=188, completion_tokens=18, cost=0.0000091)
        response["choices"][0]["message"]["content"] = "rejected private text"
        return response

    row, calls = pipeline.run(cases()[0], "test", tmp_path/"missing", send, lambda: True,
                              client=client)
    assert row["trace_id"] == calls[0]["trace_id"] == "test-trace"
    assert not row["solved"]
    details = generation.update.call_args.kwargs
    assert details["usage_details"] == {"input": 188, "output": 18}
    assert details["cost_details"] == {"total": 0.0000091}
    assert "rejected private text" not in str(client.mock_calls)
    root.end.assert_called_once()


def test_trace_failure_preserves_csv(tmp_path):
    from unittest.mock import MagicMock
    client = MagicMock()
    client.start_observation.side_effect = RuntimeError("offline")
    folder = tmp_path / "offline"
    benchmark.benchmark(folder, cases()[:1], benchmark.mock, Decimal(0), True, client)
    assert [r["solved"] for r in rows(folder / "runs.csv")] == ["1"] * 3


def test_pacing(monkeypatch):
    clock = [1.0]
    monkeypatch.setattr(benchmark.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(benchmark.time, "sleep", lambda t: clock.__setitem__(0, clock[0]+t))
    limiter = benchmark.Pacer(1.15)
    limiter.wait()
    clock[0] += 0.4
    limiter.wait()
    assert clock[0] == pytest.approx(2.15)


def test_local_rejection_and_rate_limit(tmp_path):
    rejected, waits = [], []

    def send(payload):
        if not waits:
            raise HTTPError("test", 429, "busy", {}, None)
        response = benchmark.mock(payload)
        response["choices"][0]["message"]["content"] = "Другой формат"
        return response

    row, calls = pipeline.run(cases()[0], "test", tmp_path/"missing", send, lambda: True,
                              waits.append, rejected=rejected.append, rate_wait=60)
    assert waits == [60] and len(calls) == 2
    assert row["solved"] == 0 and not row["draft"]
    assert rejected[0]["received"] == "Другой формат"
    assert "Другой формат" not in str(calls)


def test_optional_final_period(tmp_path):
    def no_period(payload):
        result = benchmark.mock(payload)
        message = result["choices"][0]["message"]
        message["content"] = message["content"].removesuffix(".")
        return result

    folder = tmp_path / "period"
    benchmark.benchmark(folder, cases()[:1], no_period, Decimal(0), True)
    summarize(folder)
    assert {r["issue"] for r in rows(folder / "issues.csv")} == {"incomplete"}
    assert all(r["solved"] == "1" and not r["draft"].endswith(".")
               for r in rows(folder / "runs.csv"))
    assert not (folder / "rejected.jsonl").read_text(encoding="utf-8")
    config = json.loads((folder / "settings.json").read_text(encoding="utf-8"))
    assert config["acceptance_rule"] == pipeline.ACCEPTANCE_RULE


def test_v2_scope():
    context = {"handoff": False, "records": [{"order_id": 1005, "status": "В обработке"}]}
    for item in (context, {"handoff": True, "records": []}):
        text = pipeline.draft(item)
        assert pipeline.matches_draft(text, item)
        assert pipeline.matches_draft(text[:-1], item)
        for invalid in (None, "", text + ".", text[:-1] + "!", text + " Дополнение"):
            assert not pipeline.matches_draft(invalid, item)
    for invalid in ("Заказ №1005 Статус: В обработке.", "Заказ №1006. Статус: В обработке",
                    "Заказ №1005. Статус: Доставлен"):
        assert not pipeline.matches_draft(invalid, context)
