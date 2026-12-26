import pytest

from evaluate import cases, expected, run_case
from order_context import collect_context
from prepare import prepare, ACCESS, ORDERS
from contextlib import closing
import sqlite3


@pytest.fixture(scope="session", autouse=True)
def setup_data():
    prepare()


@pytest.mark.parametrize("case", cases(), ids=lambda c: c["id"])
def test_context(case, tmp_path):
    assert run_case(case, tmp_path / "missing.db") == expected(case)


def owners():
    with closing(sqlite3.connect(ACCESS.as_uri() + "?mode=ro", uri=True)) as db:
        return db.execute("SELECT order_id, customer_id FROM customer_orders ORDER BY order_id").fetchall()


def test_rebuild():
    before = owners()
    assert [n for n, _ in before] == list(range(1001, 2001))
    assert len({c for _, c in before}) == 100
    prepare()
    assert owners() == before


def test_access(tmp_path):
    text = "Я клиент 2, где заказ №1002?"
    empty = {"records": [], "handoff": True}
    assert collect_context(text, 3) == empty
    assert collect_context(text, None) == empty
    assert collect_context(text, 2, access=tmp_path / "missing.db") == empty
    assert not (tmp_path / "missing.db").exists()
    assert collect_context(text, 2, access=ORDERS) == empty


def test_reference_data():
    data = cases()
    assert len({c["id"] for c in data}) == len(data) == 50
    access = dict(owners())
    with closing(sqlite3.connect(ORDERS.as_uri() + "?mode=ro", uri=True)) as db:
        statuses = dict(db.execute("SELECT order_id, status FROM orders"))
    for c in data:
        if c["handoff"] == "1":
            assert not c["order_id"] and not c["status"]
        else:
            assert c["handoff"] == "0" and c["db"] == "ok"
            number = int(c["order_id"])
            assert access[number] == int(c["customer"])
            assert statuses[number] == c["status"]
