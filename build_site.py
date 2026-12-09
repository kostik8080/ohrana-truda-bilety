# -*- coding: utf-8 -*-
"""Собирает одностраничное приложение index.html из tickets.json, quiz.json и key_rules.json."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "tickets.json"
QUIZ = ROOT / "quiz.json"
RULES = ROOT / "key_rules.json"
TEMPLATE = ROOT / "template.html"
OUT = ROOT / "index.html"


def validate_rules(raw) -> list[str]:
    errors = []
    if not isinstance(raw, dict):
        return ["key_rules.json: ожидается объект"]
    if not isinstance(raw.get("title"), str) or not raw["title"].strip():
        errors.append("key_rules.json: нет title")
    if not isinstance(raw.get("intro"), str) or not raw["intro"].strip():
        errors.append("key_rules.json: нет intro")
    rules = raw.get("rules")
    if not isinstance(rules, list) or not rules:
        errors.append("key_rules.json: rules должен быть непустым списком")
        return errors
    numbers = []
    for i, r in enumerate(rules, 1):
        where = f"Правило {i}"
        if not isinstance(r, dict):
            errors.append(f"{where}: ожидается объект")
            continue
        num = r.get("number")
        if not isinstance(num, int) or isinstance(num, bool):
            errors.append(f"{where}: number должен быть целым числом")
        else:
            numbers.append(num)
        if not isinstance(r.get("title"), str) or not r["title"].strip():
            errors.append(f"{where}: нет title")
        for field in ("details", "subitems"):
            value = r.get(field, [])
            if not isinstance(value, list) or any(not isinstance(x, str) or not x.strip() for x in value):
                errors.append(f"{where}: {field} должен быть списком непустых строк")
        for field in ("subhead",):
            value = r.get(field, "")
            if not isinstance(value, str):
                errors.append(f"{where}: {field} должен быть строкой")
    if len(numbers) != len(set(numbers)):
        errors.append("key_rules.json: номера правил повторяются")
    return errors


def main() -> int:
    data = json.loads(DATA.read_text(encoding="utf-8"))
    quiz = json.loads(QUIZ.read_text(encoding="utf-8"))
    rules = json.loads(RULES.read_text(encoding="utf-8"))

    app = {
        "title": data.get("title", "Экзаменационные билеты"),
        "subtitle": data.get("subtitle", ""),
        "tickets": [],
    }

    errors = validate_rules(rules)

    numbers = {str(t["number"]) for t in data["tickets"]}
    for n in sorted(set(quiz) - numbers, key=lambda x: (not x.isdigit(), x)):
        errors.append(f"Билет {n}: варианты ответов есть, а билета нет в tickets.json")

    for t in sorted(data["tickets"], key=lambda x: x["number"]):
        n = str(t["number"])
        entries = quiz.get(n)
        if entries is None:
            errors.append(f"Билет {n}: нет вариантов ответов")
            continue
        if len(entries) != len(t["questions"]):
            errors.append(f"Билет {n}: {len(entries)} наборов на {len(t['questions'])} вопросов")
            continue

        questions = []
        for i, (item, entry) in enumerate(zip(t["questions"], entries), 1):
            where = f"Билет {n}, вопрос {i}"
            if not isinstance(entry, dict):
                errors.append(f'{where}: ожидается объект {{"correct": ..., "options": [...]}}')
                continue
            opts = entry.get("options")
            correct = entry.get("correct")
            if not isinstance(opts, list):
                errors.append(f"{where}: options должен быть списком")
                continue
            if len(opts) != 4:
                errors.append(f"{where}: {len(opts)} вариантов вместо 4")
            if len(set(opts)) != len(opts):
                errors.append(f"{where}: повторяющиеся варианты")
            if any(not isinstance(o, str) or not o.strip() for o in opts):
                errors.append(f"{where}: пустой или нестроковый вариант")
            if not isinstance(correct, int) or isinstance(correct, bool) or not 0 <= correct < len(opts):
                errors.append(f"{where}: correct должен быть индексом от 0 до {len(opts) - 1}")
                continue
            questions.append({"q": item["q"], "a": item["a"], "options": opts, "correct": correct})

        app["tickets"].append({"number": t["number"], "questions": questions})

    if errors:
        print("ОШИБКИ:")
        for e in errors:
            print(" -", e)
        return 1

    def dump(obj):
        return json.dumps(obj, ensure_ascii=False).replace("</", "<\\/")

    html = TEMPLATE.read_text(encoding="utf-8")
    for marker, payload in (("__APP_DATA__", app), ("__RULES_DATA__", rules)):
        if marker not in html:
            print(f"В шаблоне нет метки {marker}")
            return 1
        html = html.replace(marker, dump(payload))
    OUT.write_text(html, encoding="utf-8")

    total_q = sum(len(t["questions"]) for t in app["tickets"])
    print(f"OK: index.html — билетов {len(app['tickets'])}, вопросов {total_q}, "
          f"вариантов {total_q * 4}, ключевых правил {len(rules['rules'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
