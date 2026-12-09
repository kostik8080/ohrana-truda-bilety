# -*- coding: utf-8 -*-
"""Собирает PDF с билетами из tickets.json.

Структура tickets.json:
{
  "title": "Экзаменационные билеты",
  "subtitle": "Дисциплина ...",
  "tickets": [
    {"number": 1,
     "questions": [
        {"q": "Текст вопроса", "a": "Текст ответа.\n- пункт\n- пункт"}
     ]}
  ]
}
Каждый билет начинается с новой страницы.
"""
import html
import json
import math
import sys
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "tickets.json"
RULES_DATA = ROOT / "key_rules.json"
OUT = ROOT / "Билеты.pdf"

# Ищем шрифт с кириллицей: сначала в fonts рядом с проектом, затем в системных.
FONT_DIRS = [
    ROOT / "fonts",
    Path("C:/Windows/Fonts"),
    Path("/usr/share/fonts/truetype/msttcorefonts"),
    Path("/usr/share/fonts/truetype/liberation"),
    Path("/usr/share/fonts/truetype/dejavu"),
    Path("/System/Library/Fonts/Supplemental"),
    Path("/Library/Fonts"),
]
FONT_PAIRS = [
    ("arial.ttf", "arialbd.ttf"),
    ("Arial.ttf", "Arial Bold.ttf"),
    ("LiberationSans-Regular.ttf", "LiberationSans-Bold.ttf"),
    ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf"),
]


def find_fonts() -> tuple[Path, str, str]:
    for d in FONT_DIRS:
        for reg, bold in FONT_PAIRS:
            if (d / reg).exists() and (d / bold).exists():
                return d, reg, bold
    raise SystemExit(
        "Не найдены шрифты с кириллицей. Положите arial.ttf и arialbd.ttf "
        "(или LiberationSans/DejaVu) в папку fonts рядом с build_pdf.py"
    )


CSS_TEMPLATE = """
@font-face { font-family: ar; src: url(__REG__); }
@font-face { font-family: ar; src: url(__BOLD__); font-weight: bold; }
body { font-family: ar; font-size: 10.2pt; line-height: 1.42; color: #111; }
h1.title { font-size: 22pt; text-align: center; margin-top: 180pt; }
p.subtitle { text-align: center; font-size: 12pt; color: #444; }
h1.ticket-head {
  font-size: 17pt; margin: 0 0 10pt 0; padding-bottom: 6pt;
  border-bottom: 1.5pt solid #222;
}
h1.rules-head {
  font-size: 17pt; margin: 0 0 10pt 0; padding-bottom: 6pt;
  border-bottom: 1.5pt solid #222;
}
p.rules-intro { font-style: italic; color: #444; margin: 0 0 12pt 0; }
div.rule { margin: 0 0 10pt 0; }
h2.rule-title { font-size: 11.5pt; font-weight: bold; margin: 10pt 0 4pt 0; }
p.rule-note { font-style: italic; color: #444; margin: 2pt 0 4pt 0; }
p.q { font-weight: bold; margin: 12pt 0 4pt 0; }
div.a { margin: 0 0 6pt 0; }
div.a p { margin: 0 0 4pt 0; }
ul { margin: 2pt 0 6pt 18pt; padding: 0; }
li { margin: 0 0 2pt 0; }
"""


def md_inline(text: str) -> str:
    """Экранирование + **жирный**."""
    out = html.escape(text)
    parts = out.split("**")
    return "".join(p if i % 2 == 0 else f"<b>{p}</b>" for i, p in enumerate(parts))


def answer_html(text: str) -> str:
    blocks, para, items = [], [], []

    def flush_para():
        nonlocal para
        if para:
            blocks.append("<p>" + "<br/>".join(md_inline(x) for x in para) + "</p>")
            para = []

    def flush_list():
        nonlocal items
        if items:
            blocks.append("<ul>" + "".join(f"<li>{md_inline(x)}</li>" for x in items) + "</ul>")
            items = []

    for raw in text.split("\n"):
        line = raw.strip()
        if not line:
            flush_para()
            flush_list()
        elif line.startswith(("- ", "• ", "– ")):
            flush_para()
            items.append(line[2:].strip())
        else:
            flush_list()
            para.append(line)
    flush_para()
    flush_list()
    return "".join(blocks) or "<p></p>"


def ticket_html(t: dict, title_page: bool) -> str:
    parts = ["<html><body>"]
    if title_page:
        parts.append(f'<h1 class="title">{html.escape(t.get("title", "Экзаменационные билеты"))}</h1>')
        if t.get("subtitle"):
            parts.append(f'<p class="subtitle">{html.escape(t["subtitle"])}</p>')
        parts.append("</body></html>")
        return "".join(parts)

    parts.append(f'<h1 class="ticket-head">Билет {t["number"]}</h1>')
    for i, item in enumerate(t["questions"], 1):
        parts.append(f'<p class="q">{i}. {md_inline(item["q"])}</p>')
        parts.append('<div class="a"><p><b>Ответ.</b></p>' + answer_html(item["a"]) + "</div>")
    parts.append("</body></html>")
    return "".join(parts)


def rules_html(rules: dict) -> str:
    """HTML раздела «Ключевые правила безопасности»."""
    parts = ["<html><body>"]
    parts.append(f'<h1 class="rules-head">{html.escape(rules["title"])}</h1>')
    if rules.get("intro"):
        parts.append(f'<p class="rules-intro">{md_inline(rules["intro"])}</p>')
    for r in rules["rules"]:
        parts.append('<div class="rule">')
        parts.append(f'<h2 class="rule-title">{r["number"]}. {md_inline(r["title"])}</h2>')
        if r.get("subhead"):
            parts.append(f'<p class="rule-note">{md_inline(r["subhead"])}</p>')
        for field in ("subitems", "details"):
            items = r.get(field) or []
            if items:
                parts.append("<ul>" + "".join(f"<li>{md_inline(x)}</li>" for x in items) + "</ul>")
        parts.append("</div>")
    parts.append("</body></html>")
    return "".join(parts)


def render(writer, doc_html: str, css: str, archive, where, page_rect, counter):
    story = pymupdf.Story(html=doc_html, user_css=css, archive=archive)
    more = 1
    while more:
        dev = writer.begin_page(page_rect)
        more, _ = story.place(where)
        story.draw(dev)
        writer.end_page()
        counter[0] += 1


def make_contents(doc, entries, font_reg, font_bold) -> int:
    """Вставляет страницы «Содержание» с кликабельными строками.

    entries — пары (подпись, страница в исходном PDF, 1-based).
    Возвращает число добавленных страниц: на столько сдвигаются разделы.
    """
    rect = doc[0].rect
    left, right = 56, rect.width - 56
    top, step, bottom = 152, 26, rect.height - 80
    per_page = max(1, int((bottom - top) // step) + 1)
    pages = max(1, math.ceil(len(entries) / per_page))
    shift = pages  # страницы содержания вставляются после титульного листа

    for p in range(pages):
        doc.new_page(pno=1 + p, width=rect.width, height=rect.height)

    # Страницы получаем только после всех вставок: ранее полученные
    # объекты Page инвалидируются при вставке новых страниц.
    page_list = []
    for p in range(pages):
        page = doc[1 + p]
        page.insert_font(fontname="F0", fontbuffer=font_reg.buffer)
        page.insert_font(fontname="F1", fontbuffer=font_bold.buffer)
        heading = "Содержание" if p == 0 else "Содержание (продолжение)"
        page.insert_text((left, 96), heading, fontname="F1", fontsize=18)
        page.draw_line((left, 112), (right, 112), color=(0.2, 0.2, 0.2), width=1)
        page_list.append(page)

    for j, (label, source_page) in enumerate(entries):
        page = page_list[j // per_page]
        y = top + (j % per_page) * step
        target = source_page + shift
        page.insert_text((left, y), label, fontname="F0", fontsize=12)

        num = str(target)
        num_w = font_reg.text_length(num, fontsize=12)
        page.insert_text((right - num_w, y), num, fontname="F0", fontsize=12,
                         color=(0.15, 0.15, 0.15))

        x1 = left + font_reg.text_length(label, fontsize=12) + 8
        x2 = right - num_w - 8
        if x2 > x1:
            page.draw_line((x1, y - 3), (x2, y - 3),
                           color=(0.6, 0.6, 0.6), width=0.8, dashes="[1 3] 0")

        link_rect = pymupdf.Rect(left - 4, y - 15, right + 4, y + 6)
        page.insert_link({
            "kind": pymupdf.LINK_GOTO,
            "from": link_rect,
            "page": target - 1,
            "to": pymupdf.Point(52, 60),
        })
    return shift


def main() -> int:
    if not DATA.exists():
        print("Нет tickets.json")
        return 1
    if not RULES_DATA.exists():
        print("Нет key_rules.json")
        return 1
    data = json.loads(DATA.read_text(encoding="utf-8"))
    rules = json.loads(RULES_DATA.read_text(encoding="utf-8"))
    tickets = sorted(data.get("tickets", []), key=lambda x: x["number"])
    if not tickets:
        print("Билетов пока нет")
        return 1

    font_dir, font_reg_file, font_bold_file = find_fonts()
    css = CSS_TEMPLATE.replace("__REG__", font_reg_file).replace("__BOLD__", font_bold_file)
    archive = pymupdf.Archive(str(font_dir))
    page_rect = pymupdf.paper_rect("a4")
    where = page_rect + (52, 46, -52, -58)

    tmp = ROOT / "_build_tmp.pdf"
    counter = [0]
    writer = pymupdf.DocumentWriter(str(tmp))
    render(writer, ticket_html(data, title_page=True), css, archive, where, page_rect, counter)
    rules_page = counter[0] + 1  # первая страница раздела с ключевыми правилами
    render(writer, rules_html(rules), css, archive, where, page_rect, counter)
    starts = {}
    for t in tickets:
        starts[t["number"]] = counter[0] + 1  # страница, с которой начнётся билет
        render(writer, ticket_html(t, title_page=False), css, archive, where, page_rect, counter)
    writer.close()

    doc = pymupdf.open(tmp)
    doc.set_metadata({"title": data.get("title", "Экзаменационные билеты"),
                      "author": "", "subject": data.get("subtitle", "")})

    font_reg = pymupdf.Font(fontfile=str(font_dir / font_reg_file))
    font_bold = pymupdf.Font(fontfile=str(font_dir / font_bold_file))
    entries = [(rules.get("title", "Ключевые правила безопасности"), rules_page)]
    entries += [(f"Билет {t['number']}", starts[t["number"]]) for t in tickets]
    shift = make_contents(doc, entries, font_reg, font_bold)

    bookmarks = [[1, "Титульный лист", 1]]
    for p in range(shift):
        title = "Содержание" if p == 0 else "Содержание (продолжение)"
        bookmarks.append([1, title, 2 + p])
    bookmarks.append([1, rules.get("title", "Ключевые правила безопасности"), rules_page + shift])
    for t in tickets:
        bookmarks.append([1, f"Билет {t['number']}", starts[t["number"]] + shift])
    doc.set_toc(bookmarks)

    total = doc.page_count
    for n, page in enumerate(doc, 1):
        label = f"{n} / {total}"
        w = pymupdf.get_text_length(label, fontname="helv", fontsize=9)
        page.insert_text((page.rect.width / 2 - w / 2, page.rect.height - 30),
                         label, fontname="helv", fontsize=9, color=(0.45, 0.45, 0.45))

    if OUT.exists():
        OUT.unlink()
    doc.save(str(OUT), garbage=4, deflate=True)
    doc.close()
    try:
        tmp.unlink(missing_ok=True)
    except PermissionError:
        pass

    print(f"OK: билетов {len(tickets)}, страниц {total}, закладок {len(bookmarks)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
