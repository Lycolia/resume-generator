"""既存の職務経歴書（docx）からresume.yamlを作る移行用スクリプト。

使い方:
    python tools/import_docx.py 職務経歴書.docx resume.yaml

docxのレイアウト（会社概要の4列の表、プロジェクトの3列の表、スキルシートの4列の表）を
前提にしている。前提に合わない箇所は標準エラー出力に報告する。
"""
from __future__ import annotations

import re
import sys
import zipfile

import yaml
from lxml import etree

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
NS = {"w": W}


def q(tag: str) -> str:
    return "{%s}%s" % (W, tag)


warnings: list[str] = []


def warn(msg: str) -> None:
    warnings.append(msg)


# ---- 段落の読み取り -------------------------------------------------------

def text_of(p) -> str:
    """段落の本文を返す。段落内の改行（w:br）は\\nにする。改ページは無視する。"""
    out = []
    for el in p.iter(q("t"), q("br"), q("tab")):
        if el.tag == q("t"):
            out.append(el.text or "")
        elif el.tag == q("br"):
            if el.get(q("type")) != "page":
                out.append("\n")
        else:
            out.append("\t")
    return "".join(out).strip()


def has_page_break(el) -> bool:
    return any(br.get(q("type")) == "page" for br in el.iter(q("br")))


def style_of(p) -> str | None:
    st = p.find("w:pPr/w:pStyle", NS)
    return st.get(q("val")) if st is not None else None


def is_bold(p) -> bool:
    """本文のあるrunがすべて太字ならTrue。混在は警告する。"""
    flags = []
    for r in p.iter(q("r")):
        if not "".join(t.text or "" for t in r.iter(q("t"))).strip():
            continue
        b = r.find("w:rPr/w:b", NS)
        flags.append(b is not None and b.get(q("val")) not in ("0", "false"))
    if flags and any(flags) and not all(flags):
        warn("太字と通常の文字が混在している段落: %r" % text_of(p)[:40])
    return bool(flags) and all(flags)


def cells(tr):
    return tr.findall("w:tc", NS)


def paras(tc):
    return tc.findall("w:p", NS)


def cell_text(tc) -> str:
    return "\n".join(t for t in (text_of(p) for p in paras(tc)) if t)


def bracket(text: str) -> str | None:
    m = re.fullmatch(r"【(.+)】", text)
    return m.group(1) if m else None


def parse_period(text: str) -> dict:
    m = re.fullmatch(r"(\d{4})/(\d{1,2})\s*[-–—~〜]\s*(?:(\d{4})/(\d{1,2})|現在)", text.strip())
    if not m:
        warn("期間を読み取れない: %r" % text)
        return {"from": text}
    period = {"from": "%s/%02d" % (m.group(1), int(m.group(2)))}
    if m.group(3):
        period["to"] = "%s/%02d" % (m.group(3), int(m.group(4)))
    return period


def split_items(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"[,、\n]", text) if s.strip()]


# ---- 表の読み取り ---------------------------------------------------------

def parse_company(tbl) -> dict:
    rows = tbl.findall("w:tr", NS)
    company = {
        "name": cell_text(cells(rows[1])[0]),
        "period": parse_period(cell_text(cells(rows[0])[0])),
    }
    labels = {"事業内容": "business", "資本金": "capital", "売上高": "sales",
              "従業員数": "employees", "上場": "listing"}
    for tr in rows[2:]:
        cs = cells(tr)
        for label_cell, value_cell in zip(cs[0::2], cs[1::2]):
            label = cell_text(label_cell)
            if label in labels:
                company[labels[label]] = cell_text(value_cell)
            else:
                warn("会社概要の未知の項目: %r" % label)
    return company


def parse_project(tbl) -> dict:
    rows = tbl.findall("w:tr", NS)
    head = [text_of(p) for p in paras(cells(rows[0])[0]) if text_of(p)]
    if len(head) != 2:
        warn("プロジェクトの見出しが2段落ではない: %r" % head)
    project = {"title": head[-1], "period": parse_period(head[0])}
    project["team_size"] = cell_text(cells(rows[1])[2])
    project["role"] = cell_text(cells(rows[2])[2])

    overview, duties, achievements = [], [], []
    section = None
    for p in paras(cells(rows[1])[0]):
        text = text_of(p)
        if not text:
            continue
        name = bracket(text)
        if name:
            section = name
            if name not in ("プロジェクト概要", "主な業務", "実績・取り組み"):
                warn("%s: 未知の見出し【%s】" % (project["title"], name))
        elif section == "プロジェクト概要":
            overview.append(text)
        elif section == "主な業務":
            duties.extend(s.strip() for s in text.split("\n") if s.strip())
        elif section == "実績・取り組み":
            if is_bold(p):
                achievements.append({"title": text, "body": []})
            elif achievements:
                achievements[-1]["body"].append(text)
            else:
                achievements.append({"body": [text]})
        else:
            warn("%s: 見出しの前に本文がある: %r" % (project["title"], text[:30]))
    project["overview"] = overview
    project["duties"] = duties
    project["achievements"] = achievements

    env, current = [], None
    for p in paras(cells(rows[4])[1]):
        text = text_of(p)
        if not text:
            continue
        name = bracket(text)
        if name:
            current = {"category": name, "tech": FlowList()}
            env.append(current)
        elif current is None:
            warn("%s: 開発環境で分類の前に項目がある: %r" % (project["title"], text))
        else:
            current["tech"].extend(split_items(text))
    project["environment"] = env
    return project


def parse_skill_table(tbl) -> dict:
    rows = tbl.findall("w:tr", NS)
    header = [cell_text(c) for c in cells(rows[0])]
    table = {"level_label": header[2], "groups": []}
    for tr in rows[1:]:
        cs = cells(tr)
        category = cell_text(cs[0])
        vm = cs[0].find("w:tcPr/w:vMerge", NS)
        if vm is None or vm.get(q("val")) == "restart":
            table["groups"].append({"category": category, "skills": []})
        table["groups"][-1]["skills"].append(
            {"name": cell_text(cs[1]), "years": cell_text(cs[2]), "level": cell_text(cs[3])})
    return table


# ---- 本文全体 -------------------------------------------------------------

def parse(docx_path: str) -> dict:
    with zipfile.ZipFile(docx_path) as z:
        body = etree.fromstring(z.read("word/document.xml")).find("w:body", NS)

    data = {"name": None, "summary": [], "strengths": [], "companies": [],
            "skill_tables": [], "self_pr": []}
    section = None
    pending_break = False
    company = None
    plain_before_section = []

    for el in body:
        kind = etree.QName(el).localname
        if kind == "p":
            text, style = text_of(el), style_of(el)
            if has_page_break(el):
                pending_break = True
            if not text:
                continue
            if style == "1":
                section = bracket(text) or text
                pending_break = False  # 章の前の改ページはテンプレート側に固定で持つ
            elif section is None:
                plain_before_section.append(text)
            elif section == "職務要約":
                data["summary"].append(text)
            elif section == "活かせる経験":
                data["strengths"].append(text)
            elif section == "参画プロジェクト":
                if style == "2":
                    company = {"name": text, "projects": []}
                    if pending_break:
                        company["page_break_before"] = True
                    pending_break = False
                    data["companies"].append(company)
                elif company is not None and "intro" not in company and not company["projects"]:
                    company["intro"] = text
                else:
                    warn("参画プロジェクトの位置づけ不明の段落: %r" % text[:40])
            elif section == "自己PR":
                if style == "2":
                    data["self_pr"].append({"title": text, "body": []})
                else:
                    data["self_pr"][-1]["body"].append(text)
            else:
                warn("未知の章 %r の段落: %r" % (section, text[:40]))
        elif kind == "tbl":
            ncols = len(el.findall("w:tblGrid/w:gridCol", NS))
            first_p = el.find(".//w:p", NS)
            brk = pending_break or (first_p is not None and has_page_break(first_p))
            pending_break = False
            if section == "参画プロジェクト" and ncols == 4:
                company = parse_company(el)
                company["projects"] = []
                if brk:
                    company["page_break_before"] = True
                data["companies"].append(company)
            elif section == "参画プロジェクト" and ncols == 3:
                project = parse_project(el)
                if brk:
                    project["page_break_before"] = True
                company["projects"].append(project)
            elif section == "スキルシート":
                table = parse_skill_table(el)
                if brk:
                    table["page_break_before"] = True
                data["skill_tables"].append(table)
            else:
                warn("章 %r に想定外の表（%d列）" % (section, ncols))

    # 冒頭は「職務経歴書」「日付」「氏名」の順。日付は出力時に付けるので取り込まない
    data["name"] = plain_before_section[-1] if plain_before_section else None
    return data


# ---- YAML出力 -------------------------------------------------------------

class FlowList(list):
    """YAMLに[a, b, c]の形で書き出すリスト。"""


class Dumper(yaml.SafeDumper):
    def increase_indent(self, flow=False, indentless=False):
        return super().increase_indent(flow, False)


def _str(dumper, value):
    if "\n" in value:
        return dumper.represent_scalar("tag:yaml.org,2002:str", value, style="|")
    return dumper.represent_scalar("tag:yaml.org,2002:str", value)


Dumper.add_representer(str, _str)
Dumper.add_representer(
    FlowList, lambda d, v: d.represent_sequence("tag:yaml.org,2002:seq", v, flow_style=True))


def dump(data: dict) -> str:
    return yaml.dump(data, Dumper=Dumper, allow_unicode=True, sort_keys=False, width=10000)


if __name__ == "__main__":
    src, dst = sys.argv[1], sys.argv[2]
    result = parse(src)
    with open(dst, "w", encoding="utf-8") as f:
        f.write(dump(result))
    for w in warnings:
        print("warning:", w, file=sys.stderr)
    print("%d社、%dプロジェクトを%sに書き出した" % (
        len(result["companies"]), sum(len(c["projects"]) for c in result["companies"]), dst))
