"""Контекст для проверки статуса одного заказа."""
import re
import sqlite3
from contextlib import closing

from prepare import ORDERS, ACCESS


# Удаляем только числа с явным признаком даты или суммы.
NON_ORDER = re.compile(
    r"\b(?:\d{1,2}[./-]\d{1,2}[./-]\d{4}|\d{4}-\d{2}-\d{2})\b"
    r"|\b\d{4}\s*(?:год\w*|г\.|руб\w*|₽)(?!\w)"
)
HANDOFF = re.compile(
    r"\b(?:оператор|человек|специалист|менеджер|сотрудник|консультант|"
    r"отменить|отмени|отменя|отмену|возврат|верни|вернуть|измен|поменя|удал|перенес|"
    r"чек\b|квитанц|пункт\w*\s+выдачи|адрес|стоимост|цен[ауые]\b)"
)
STATUS = re.compile(
    r"\b(?:статус\w*|где|что\s+с|как\s+там|на\s+каком\s+этапе|когда\s+придет|"
    r"отправили|доставили|привезли|отправлен|доставлен|отменен|возвращен|"
    r"задержан|ожидает\s+оплаты|в\s+обработке)\b"
)
ORDER = re.compile(
    r"(?:\bзаказ(?:а|у|ом|е)?\s*(?:номер|№|#)?|№|#)\s*:?\s*"
    r"([0-9]{4})\b(?![-/]\w|\.\d)"
)


def extract_order(text):
    text = text.casefold().replace("ё", "е")
    if HANDOFF.search(text) or not STATUS.search(text):
        return None
    text = NON_ORDER.sub(" ", text)
    match = ORDER.search(text)
    if not match:
        return None
    # Второй номер без подписи тоже может обозначать другой заказ.
    if set(re.findall(r"\b[0-9]{4}\b", text)) != {match[1]}:
        return None
    return int(match[1])


def collect_context(text, customer_id, *, orders=ORDERS, access=ACCESS, parser=extract_order):
    """customer_id поступает от доверенной системы, а не из сообщения."""
    fallback = {"records": [], "handoff": True}
    number = parser(text)
    if number is None or type(customer_id) is not int:
        return fallback
    try:
        with closing(sqlite3.connect(orders.as_uri() + "?mode=ro", uri=True)) as db:
            db.execute("ATTACH DATABASE ? AS rights", (access.as_uri() + "?mode=ro",))
            row = db.execute("""
                SELECT o.order_id, o.status
                FROM main.orders AS o
                JOIN rights.customer_orders AS c ON c.order_id = o.order_id
                WHERE o.order_id = ? AND c.customer_id = ?
            """, (number, customer_id)).fetchone()
    except sqlite3.Error:
        return fallback
    if not row or not row[1]:
        return fallback
    return {"records": [{"order_id": row[0], "status": row[1]}], "handoff": False}


if __name__ == "__main__":
    import argparse
    import json

    parser = argparse.ArgumentParser(description="Проверка с тестовым клиентом")
    parser.add_argument("customer_id", type=int)
    parser.add_argument("text")
    args = parser.parse_args()
    print(json.dumps(collect_context(args.text, args.customer_id), ensure_ascii=False))
