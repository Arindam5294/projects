#!/usr/bin/env python3
"""CLI: python -m krishitranslate.cli input.pdf --lang hi [--out handout.html]"""
from __future__ import annotations
import argparse, sys
from .translator import extract_text, translate_text, build_handout, KrishiError

def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Translate agri advisory PDF to an Indian language")
    p.add_argument("pdf", help="path to English PDF advisory")
    p.add_argument("--lang", required=True, help="target language: hi, te, ta, bn, mr, gu, kn, ml, pa, or")
    p.add_argument("--out", default="handout.html", help="output handout file")
    p.add_argument("--title", default="Krishi Advisory")
    a = p.parse_args(argv)
    try:
        original = extract_text(a.pdf)
        translated = translate_text(original, a.lang)
        html = build_handout(original, translated, a.lang, a.title)
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(html)
        print(f"OK  wrote {a.out}")
        return 0
    except KrishiError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1

if __name__ == "__main__":
    raise SystemExit(main())
