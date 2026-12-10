"""コマンドライン。python -m resume_generator resume.yaml で3形式を出力する。"""
from __future__ import annotations

import argparse
import datetime
import sys
from pathlib import Path

from . import model, render

ROOT = Path(__file__).resolve().parent.parent
FORMATS = {
    "docx": ("resume.docx", render.render_docx),
    "md": ("resume.md.j2", render.render_text),
    "txt": ("resume.txt.j2", render.render_text),
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="resume_generator", description=__doc__)
    parser.add_argument("source", type=Path, help="resume.yaml")
    parser.add_argument("-f", "--format", action="append", choices=sorted(FORMATS),
                        help="出力形式。複数指定できる。省略するとすべて出力する")
    parser.add_argument("-o", "--out-dir", type=Path, default=Path("out"), help="出力先（既定: out）")
    parser.add_argument("--name", default="職務経歴書", help="出力ファイル名の拡張子を除いた部分")
    parser.add_argument("--date", type=datetime.date.fromisoformat, default=datetime.date.today(),
                        help="「◯年◯月◯日現在」に使う日付。YYYY-MM-DD（既定: 今日）")
    parser.add_argument("--templates", type=Path, default=ROOT / "templates", help="テンプレートのディレクトリ")
    args = parser.parse_args(argv)

    try:
        data = model.load(args.source)
    except model.ResumeError as e:
        print(e, file=sys.stderr)
        return 1

    args.out_dir.mkdir(parents=True, exist_ok=True)
    for fmt in args.format or sorted(FORMATS):
        template_name, renderer = FORMATS[fmt]
        output = args.out_dir / ("%s.%s" % (args.name, fmt))
        renderer(data, args.templates / template_name, output, args.date)
        print(output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
