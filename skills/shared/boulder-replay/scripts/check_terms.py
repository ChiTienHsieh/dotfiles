"""Suggest preferred move labels without rewriting captions or speech."""
import argparse
import json
import re
import sys
from pathlib import Path

TERMS = Path(__file__).resolve().parents[1] / "references" / "caption_terms.json"


def suggestions(plan):
    terms = json.loads(TERMS.read_text(encoding="utf-8"))
    for number, row in enumerate(plan["moves"], 1):
        for lang, offset in (("TW", 3), ("EN", 4)):
            fields = row[offset::2]
            for preferred, aliases in terms.items():
                present = any(re.search(rf"\b{re.escape(preferred)}\b", s, re.I)
                              for s in fields if s)
                for field, text in zip(("主標", "小字"), fields):
                    if not text:
                        continue
                    for alias in aliases:
                        if alias not in text:
                            continue
                        advice = (f"只保留「{preferred}」，刪除重複直譯" if present
                                  else f"建議改用「{preferred}」")
                        yield f"moves 第 {number} 列（{row[0]}s）{lang} {field}：「{alias}」→ {advice}"


def report(plan):
    issues = list(suggestions(plan))
    for issue in issues:
        print(issue, file=sys.stderr)
    return bool(issues)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    args = parser.parse_args()
    plan = json.loads(args.plan.read_text(encoding="utf-8"))
    if not isinstance(plan.get("moves"), list) or not plan["moves"]:
        parser.error("Supply at least one move in moves")
    raise SystemExit(int(report(plan)))
