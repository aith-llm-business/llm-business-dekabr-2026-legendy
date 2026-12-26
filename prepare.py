"""Восстановление учебных данных и независимой таблицы доступа."""
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / ".cache"
ORDERS = CACHE / "orders_1000.db"
ACCESS = CACHE / "access.db"


def prepare():
    CACHE.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=CACHE) as tmp:
        orders = Path(tmp) / ORDERS.name
        access = Path(tmp) / ACCESS.name
        with closing(sqlite3.connect(orders)) as db:
            db.executescript((ROOT / "orders_1000.sql").read_text(encoding="utf-8"))
            ids = [row[0] for row in db.execute("SELECT order_id FROM orders ORDER BY order_id")]
            statuses = db.execute("SELECT count(DISTINCT status) FROM orders").fetchone()[0]
            if ids != list(range(1001, 2001)) or statuses != 7:
                raise ValueError("Проверьте состав исходной базы заказов")
        with closing(sqlite3.connect(access)) as db, db:
            db.execute("CREATE TABLE customer_orders(customer_id INTEGER NOT NULL, order_id INTEGER PRIMARY KEY)")
            db.executemany("INSERT INTO customer_orders VALUES (?, ?)",
                           [((number - 1) % 100 + 1, number) for number in ids])
        orders.replace(ORDERS)
        access.replace(ACCESS)


if __name__ == "__main__":
    prepare()
    print("Подготовлено 1000 заказов, 7 статусов, 100 клиентов.")
