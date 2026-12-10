"""出力の検証。pytest で実行する。"""
import datetime
import importlib.util
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from resume_generator import cli, model, render  # noqa: E402

spec = importlib.util.spec_from_file_location("import_docx", ROOT / "tools" / "import_docx.py")
import_docx = importlib.util.module_from_spec(spec)
spec.loader.exec_module(import_docx)

DATE = datetime.date(2026, 12, 9)


def strip_defaults(node):
    """読み込み時に補った既定値（None、False、空のリスト）を除く。"""
    if isinstance(node, dict):
        return {k: strip_defaults(v) for k, v in node.items() if v not in (None, False, [])}
    if isinstance(node, list):
        return [strip_defaults(v) for v in node]
    return node


def test_docx_roundtrip(tmp_path):
    """Wordに出力した内容を読み戻すと、resume.yamlと一致する。"""
    data = model.load(ROOT / "resume.yaml")
    out = tmp_path / "resume.docx"
    render.render_docx(data, ROOT / "templates" / "resume.docx", out, DATE)

    restored = import_docx.parse(str(out))
    text = import_docx.dump(restored).replace(" ", " ")
    assert import_docx.warnings == []
    assert import_docx.yaml.safe_load(text) == strip_defaults(data)


@pytest.mark.parametrize("fmt", ["md", "txt"])
def test_text_output_has_no_template_tags(tmp_path, fmt):
    assert cli.main([str(ROOT / "resume.yaml"), "-f", fmt, "-o", str(tmp_path)]) == 0
    text = (tmp_path / ("職務経歴書." + fmt)).read_text(encoding="utf-8")
    data = model.load(ROOT / "resume.yaml")
    assert not re.search(r"{[{%]|[%}]}", text)
    assert "\n\n\n" not in text
    for company in data["companies"]:
        assert company["name"] in text
        for project in company["projects"]:
            assert project["title"] in text


def test_validation_reports_all_errors(tmp_path):
    src = tmp_path / "resume.yaml"
    src.write_text(
        "name: 山田 太郎\n"
        "companies:\n"
        "  - name: 株式会社A\n"
        "    projects:\n"
        "      - title: P1\n"
        "        period: {from: 2020/4}\n",
        encoding="utf-8")
    with pytest.raises(model.ResumeError) as e:
        model.load(src)
    message = str(e.value)
    assert "team_sizeがない" in message and "roleがない" in message and "YYYY/MM" in message


def test_escapes_xml_special_characters(tmp_path):
    data = model.load(ROOT / "resume.yaml")
    data["companies"][0]["projects"][0]["title"] = "R&D <基盤> 開発"
    out = tmp_path / "resume.docx"
    render.render_docx(data, ROOT / "templates" / "resume.docx", out, DATE)
    restored = import_docx.parse(str(out))
    assert restored["companies"][0]["projects"][0]["title"] == "R&D <基盤> 開発"
