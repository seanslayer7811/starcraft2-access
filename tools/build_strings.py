"""Merge the game's string tables (dumped by tools/casc.py) into data/strings.json.

The archive holds several GameStrings.txt files (one per mod, and older
copies). All are merged; when two disagree, the value seen in more tables wins.

    python tools/build_strings.py
    python tools/build_strings.py find TEXT     # keys whose key or value contains TEXT
"""
import collections
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "data", "casc", "strings")
OUT = os.path.join(ROOT, "data", "strings.json")


def build():
    votes = collections.defaultdict(collections.Counter)
    for name in os.listdir(SRC):
        with open(os.path.join(SRC, name), encoding="utf-8-sig", errors="replace") as f:
            for line in f:
                key, sep, value = line.rstrip("\r\n").partition("=")
                if sep and key and " " not in key:
                    votes[key][value] += 1
    table = {k: c.most_common(1)[0][0] for k, c in votes.items()}
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(table, f, ensure_ascii=False, sort_keys=True, indent=0)
    print(f"{len(table)} strings -> {OUT}")
    # The menu reader only needs the interface strings; this loads in a blink.
    ui = {k: v for k, v in table.items() if k.startswith("UI/")}
    with open(OUT.replace("strings.json", "ui_strings.json"), "w", encoding="utf-8") as f:
        json.dump(ui, f, ensure_ascii=False, sort_keys=True, indent=0)
    print(f"{len(ui)} interface strings -> ui_strings.json")


def find(text):
    with open(OUT, encoding="utf-8") as f:
        table = json.load(f)
    text = text.lower()
    for k, v in table.items():
        if text in k.lower() or text in v.lower():
            print(f"{k} = {v[:120]}")


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "find":
        find(" ".join(sys.argv[2:]))
    else:
        build()
