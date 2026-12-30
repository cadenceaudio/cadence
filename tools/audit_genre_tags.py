#!/usr/bin/env python3
"""List library genre tags the genre tree handles poorly, so aliases get added deliberately.

Usage: PYTHONPATH=src python3 tools/audit_genre_tags.py [--min 100] [--limit 40]
Sections: compound slash tags (check they roll up where you expect), unmapped tags (become their own genre),
and tags that map to a different-looking genre (check the target is right).
"""
import argparse
import collections
import sys

import genre_picks as gp
import genre_tree as gt


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--min", type=int, default=100)
    ap.add_argument("--limit", type=int, default=40)
    args = ap.parse_args()
    counts = collections.Counter()
    for r in gp.load_rows():
        for t in set(gp._parse_list(r.get("genres")) + gp._parse_list(r.get("styles"))):
            counts[t] += 1
    known = set(gt.genres())
    sections = {"compound slash tags": [], "unmapped (own genre)": [], "alias-mapped (verify target)": []}
    for tag, n in counts.most_common():
        if n < args.min:
            continue
        out = gt.normalize_tag(tag)
        if "/" in tag and len(out) == 1 and "/" in out[0]:
            sections["compound slash tags"].append((n, tag, out, gt.ancestors(out[0])))
        elif any(g not in known or g == _t(tag) and gt.parent_of(g) is None and g not in _spec_names() for g in out):
            sections["unmapped (own genre)"].append((n, tag, out, []))
        elif out and gt._key(tag) not in {gt._key(g) for g in out}:
            sections["alias-mapped (verify target)"].append((n, tag, out, []))
    for name, items in sections.items():
        print(f"\n== {name} ({len(items)})")
        for n, tag, out, anc in items[:args.limit]:
            print(f"{n:7} {tag!r} -> {out}" + (f" under {anc}" if anc else ""))
    return 0


def _t(tag):
    return gt._title(tag)


def _spec_names():
    return set(gt.SPEC_NAMES)


if __name__ == "__main__":
    sys.exit(main())
