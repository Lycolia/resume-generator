"""Word、Markdown、plaintextへの出力。"""
from __future__ import annotations

import datetime
from pathlib import Path

import jinja2
from docxtpl import DocxTemplate
from lxml import etree

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"

# CT_TcPrの子要素の順序（ECMA-376）。docxtplの{% vm %}がvMergeを末尾に足すので並べ直す
TCPR_ORDER = ["cnfStyle", "tcW", "gridSpan", "hMerge", "vMerge", "tcBorders", "shd", "noWrap",
              "tcMar", "textDirection", "tcFitText", "vAlign", "hideMark", "headers",
              "cellIns", "cellDel", "cellMerge", "tcPrChange"]


def format_period(period: dict) -> str:
    """{'from': '2020/04', 'to': '2020/11'}を「2020/04 – 2020/11」にする。toがなければ「現在」。"""
    return "%s – %s" % (period["from"], period.get("to") or "現在")


def nowrap(text: str) -> str:
    """Wordが「GitHub Actions」のような名前の途中で折り返さないよう、空白を改行しない空白にする。"""
    return str(text).replace(" ", " ")


def format_date(date: datetime.date) -> str:
    return "%d年%d月%d日現在" % (date.year, date.month, date.day)


def _environment(loader: jinja2.BaseLoader | None, autoescape: bool) -> jinja2.Environment:
    env = jinja2.Environment(loader=loader, autoescape=autoescape, trim_blocks=True,
                             lstrip_blocks=True, keep_trailing_newline=True,
                             undefined=jinja2.StrictUndefined)
    env.filters["period"] = format_period
    env.filters["nowrap"] = nowrap
    return env


def _context(data: dict, date: datetime.date) -> dict:
    return {**data, "date": format_date(date)}


def render_text(data: dict, template: Path, output: Path, date: datetime.date) -> None:
    """Jinja2のテキストテンプレート（Markdown、plaintext）で出力する。"""
    env = _environment(jinja2.FileSystemLoader(template.parent), autoescape=False)
    text = env.get_template(template.name).render(_context(data, date))
    output.write_text(text, encoding="utf-8")


def _fix_table_cells(body) -> None:
    for tcpr in body.iter("{%s}tcPr" % W):
        children = list(tcpr)
        order = lambda el: TCPR_ORDER.index(etree.QName(el).localname)
        if [order(c) for c in children] != sorted(order(c) for c in children):
            for child in sorted(children, key=order):
                tcpr.append(child)
    for tc in body.iter("{%s}tc" % W):
        # セルは段落で終わる必要がある。繰り返しが0件のセルに空の段落を足す
        if len(tc) == 0 or tc[-1].tag != "{%s}p" % W:
            etree.SubElement(tc, "{%s}p" % W)


def render_docx(data: dict, template: Path, output: Path, date: datetime.date) -> None:
    """Wordのテンプレート（docxtpl）で出力する。"""
    tpl = DocxTemplate(str(template))
    # autoescape=Trueで、本文中の & < > をXMLとして安全に出力する
    tpl.render(_context(data, date), _environment(None, autoescape=True))
    _fix_table_cells(tpl.docx.element.body)
    tpl.save(str(output))
