"""resume.yamlの読み込みと検証。"""
from __future__ import annotations

import re
from pathlib import Path

import yaml

PERIOD = re.compile(r"\d{4}/\d{2}")


class ResumeError(Exception):
    """resume.yamlの内容に誤りがある。"""


def _require(node: dict, keys: tuple[str, ...], where: str, errors: list[str]) -> None:
    for key in keys:
        if node.get(key) in (None, "", []):
            errors.append("%s: %sがない" % (where, key))


def _check_period(node: dict, where: str, errors: list[str]) -> None:
    period = node.get("period")
    if not isinstance(period, dict) or "from" not in period:
        errors.append("%s: period.fromがない" % where)
        return
    for key in ("from", "to"):
        value = period.get(key)
        if value is not None and not PERIOD.fullmatch(str(value)):
            errors.append("%s: period.%sをYYYY/MMの形式で書く（現在の値: %r）" % (where, key, value))


def validate(data: dict) -> None:
    """必須項目と期間の形式を確かめる。誤りをすべて集めてからResumeErrorを送出する。"""
    errors: list[str] = []
    _require(data, ("name", "companies"), "resume", errors)
    for company in data.get("companies") or []:
        where = "会社「%s」" % company.get("name", "?")
        _require(company, ("name", "projects"), where, errors)
        if company.get("business"):
            # 会社概要の表を出す会社は、表の項目をすべて書く
            _require(company, ("capital", "sales", "employees", "listing"), where, errors)
            _check_period(company, where, errors)
        for project in company.get("projects") or []:
            pwhere = "%s のプロジェクト「%s」" % (where, project.get("title", "?"))
            _require(project, ("title", "team_size", "role"), pwhere, errors)
            _check_period(project, pwhere, errors)
            for env in project.get("environment") or []:
                _require(env, ("category", "tech"), pwhere + " の開発環境", errors)
    for table in data.get("skill_tables") or []:
        for group in table.get("groups") or []:
            _require(group, ("category", "skills"), "スキルシート", errors)
    if errors:
        raise ResumeError("\n".join(errors))


def load(path: str | Path) -> dict:
    with open(path, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    if not isinstance(data, dict):
        raise ResumeError("%s: 最上位がマッピングではない" % path)
    # 省略できる項目に既定値を入れ、テンプレートから常に参照できるようにする
    for key in ("summary", "strengths", "companies", "skill_tables", "self_pr"):
        data.setdefault(key, [])
    for company in data["companies"]:
        for key in ("period", "business", "capital", "sales", "employees", "listing", "intro"):
            company.setdefault(key, None)
        company.setdefault("page_break_before", False)
        company.setdefault("projects", [])
        for project in company["projects"]:
            project.setdefault("page_break_before", False)
            for key in ("overview", "duties", "achievements", "environment"):
                project.setdefault(key, [])
            for achievement in project["achievements"]:
                achievement.setdefault("title", None)
                achievement.setdefault("body", [])
    for table in data["skill_tables"]:
        table.setdefault("page_break_before", False)
        table.setdefault("level_label", "スキルレベル")
        table.setdefault("groups", [])
    validate(data)
    return data
