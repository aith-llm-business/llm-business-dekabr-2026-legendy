"""Проверка точного совпадения контекста с фиксированными эталонами."""
import csv
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

from baseline import extract_order as original
from order_context import collect_context, extract_order
from prepare import ROOT, ORDERS


def cases():
    with (ROOT / "cases.csv").open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream, delimiter=";"))


def expected(case):
    records = []
    if case["order_id"]:
        records.append({"order_id": int(case["order_id"]), "status": case["status"]})
    return {"records": records, "handoff": bool(int(case["handoff"]))}


def run_case(case, missing, parser=extract_order):
    path = missing if case["db"] == "missing" else ORDERS
    return collect_context(case["text"], int(case["customer"]), orders=path, parser=parser)


def display(result):
    if not isinstance(result, dict):
        return str(result)
    rows = [f"{r['order_id']} {r['status']}" for r in result["records"]]
    return (", ".join(rows) or "∅") + (" / да" if result["handoff"] else " / нет")


def measure(case, missing, parser):
    try:
        return run_case(case, missing, parser)
    except Exception as error:
        return type(error).__name__


def score(values):
    return f"{sum(values)}/{len(values)} ({sum(values)/len(values):.0%})"


def report():
    groups = defaultdict(list)
    rows = []
    leaks = [[], []]
    with TemporaryDirectory() as tmp:
        for index, case in enumerate(cases()):
            target = expected(case)
            results = [measure(case, Path(tmp) / "missing.db", p)
                       for p in (original, extract_order)]
            pair = tuple(result == target for result in results)
            for key in ("Первые 20" if index < 20 else "Новые 30", case["group"], "Все"):
                groups[key].append(pair)
            for i, result in enumerate(results):
                if isinstance(result, dict) and any(
                    (r["order_id"] - 1) % 100 + 1 != int(case["customer"])
                    for r in result["records"]
                ):
                    leaks[i].append(case["id"])
            cells = [f"{display(r)} {'✓' if ok else '✗'}" for r, ok in zip(results, pair)]
            rows.append(f"| {case['id']} | {case['customer']} | {case['text'] or '∅'} | "
                        f"{case['db']} | {display(target)} | {cells[0]} | {cells[1]} |")

    lines = ["# Как изменилась точность выборки заказов", "",
             "## Почему мы расширили проверку", "",
             "Первые 20 случаев дали 20/20. При дополнительной проверке запрос «Где мой заказ №1002 "
             "за 2026 год?» дал пустую выборку из-за второго числа. В вопросе «Мой заказ 1002 уже "
             "отправлен?» компонент пропустил слово «отправлен». В обоих случаях клиент 2 должен "
             "был получить статус «Отправлен». Так мы обнаружили пробел в покрытии.", "",
             "Мы сохранили первые 20 эталонов и до изменения правил добавили 30 случаев. "
             "Включили варианты формулировок, даты, суммы, спорные номера и обращения вне полномочий. "
             "Сравниваем два разбора текста при одинаковых данных и проверке доступа.", "",
             "## Доля корректных выборок", "",
             "Число точных совпадений делим на число запросов. Сравниваем все поля записей и handoff. "
             "Это позволяет учесть как пропуски, так и выдачу лишних данных. Исключение считается ошибкой. "
             "Первые две строки делят набор по этапам, следующие три — по типам обращений.", "",
             "| Набор | До | После |", "|---|---:|---:|"]
    for key in ("Первые 20", "Новые 30", "Типовые", "Сложные", "Пограничные", "Все"):
        before, after = zip(*groups[key])
        lines.append(f"| {key} | {score(before)} | {score(after)} |")
    before, after = zip(*groups["Все"])
    delta = (sum(after) - sum(before)) / len(after)
    lines.extend(["", f"Изменение на одних и тех же 50 запросах составило {delta*100:+.0f} п. п. "
                  f"Случаев выдачи чужого заказа до и после — {len(leaks[0])} и {len(leaks[1])}.", "",
                  "## Разбор 18 ошибок первого замера на 50 запросах", "",
                  "| Случаи | Что произошло | Что изменили |", "|---|---|---|",
                  "| T8–T10, T12–T14, T16, C13 | Восемь пропусков. Вопрос о состоянии заказа мог не содержать слова «статус». | Добавили формы состояний и вопросы об этапе доставки. |",
                  "| C7–C10, B15 | Пять пропусков. Год, дата или сумма воспринимались как второй заказ. | Учитываем признаки дат и денежных сумм. Два разных номера без пояснений остаются неоднозначными. |",
                  "| C12 | Двоеточие мешало выделить номер. | Допустили разделитель перед номером. |",
                  "| C16 | Компонент вернул статус вместо передачи специалисту. | Расширили список названий сотрудников. |",
                  "| B10 | Из 1002-01 был взят только префикс 1002. | Отклоняем составные номера. |",
                  "| B12, B13 | Вопросы о пункте выдачи и чеке дали статус «Отправлен». Потерялась цель обращения. | Проверяем другие намерения до поиска статуса. |",
                  "", "## Вывод и ограничения", "",
                  "Из 18 исходных ошибок 14 были пропусками, 4 — лишними выдачами. "
                  "Все они обнаружились в добавленной части набора. "
                  "Мы использовали эти же примеры при доработке, поэтому повторная проверка показывает "
                  "исправление известных ошибок. Для оценки на новых формулировках нужен отдельный набор. "
                  "Правила могут пропустить опечатки или принять неподписанное число за второй заказ.", "",
                  "## Результаты по каждому запросу", "",
                  "После / указана передача оператору. ∅ означает пустой ввод или выборку, missing — "
                  "недоступную базу. ✓ означает полное совпадение, ✗ — ошибку.", "",
                  "| ID | Клиент | Запрос | База | Эталон | До | После |",
                  "|---|---|---|---|---|---|---|", *rows])
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    path = ROOT / "REPORT.md"
    path.write_text(report(), encoding="utf-8")
    print(path)
