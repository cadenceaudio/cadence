#!/usr/bin/env python3
"""Generate docs/FEATURE_GUIDE.md from Cadence's built-in HelpAndSetupGuideView*.swift files.

Usage:
    python3 scripts/generate_feature_guide.py           # regenerate docs/FEATURE_GUIDE.md
    python3 scripts/generate_feature_guide.py --check   # exit 1 if docs/FEATURE_GUIDE.md is out of sync
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
SETTINGS_DIR = REPO_ROOT / "mac_companion" / "Sources" / "Cadence" / "Settings"
SWIFT_SOURCES = [
    SETTINGS_DIR / "HelpAndSetupGuideView.swift",
    SETTINGS_DIR / "HelpAndSetupGuideView+CurationMethods.swift",
    SETTINGS_DIR / "HelpAndSetupGuideView+ExtraTopics.swift",
]
OUT_PATH = REPO_ROOT / "docs" / "FEATURE_GUIDE.md"

SECTION_IMAGES: Dict[str, List[Tuple[str, str]]] = {
    "How Music Services & Intelligence Graphs Interoperate": [
        ("images/menubar_popover.png", "Continuum Menu Bar Studio"),
    ],
    "Playlists & Generation Archive": [
        ("images/studio_playlists_archive.png", "Playlists and Generation Archive"),
    ],
    "Floating Mini Player & Unrated Track Nudge": [
        ("images/floating_mini_player.png", "Floating Mini Player for Sonos and Plex"),
    ],
    "Bidirectional Ratings Sync & Conflict Resolution": [
        ("images/ratings_sync.png", "Bidirectional Plex and Navidrome Ratings Sync"),
    ],
    "Flow Auto-Push & Sleep / Offline Resilience": [
        ("images/studio_daily_cadence.png", "Flow Living Context & Shift Timeline"),
    ],
    "Picks & Personal Mixes": [
        ("images/studio_cadence_picks.png", "Picks and Personal Mixes"),
    ],
    "Fit Workout Soundtracks (Hevy)": [
        ("images/studio_cadence_fit.png", "Fit Hevy Workout Playlists"),
    ],
    "Crate Digger Discovery": [
        ("images/studio_crate_digger.png", "Crate Digger Discovery Engine"),
    ],
    "AI Curators, Local LLMs & Zero-Key Fallback": [
        ("images/studio_ai_dj.png", "AI DJ Studio & Vibe Archetypes"),
    ],
    "Remote Web Access & Pairing": [
        ("images/web_studio.png", "Continuum Web Studio"),
        ("images/web_remote_mobile.png", "Continuum Mobile Remote Controller"),
    ],
    "Theme Studio, Appearance & Clock Format": [
        ("images/theme_presets.png", "Darkroom Monochrome Theme Studio"),
    ],
}

CHAPTERS: List[Tuple[str, List[str]]] = [
    ("1. Architecture & Media Libraries", [
        "How Music Services & Intelligence Graphs Interoperate",
        "Playlists & Generation Archive",
    ]),
    ("2. Playback, Track Rating & Ratings Sync", [
        "Floating Mini Player & Unrated Track Nudge",
        "Bidirectional Ratings Sync & Conflict Resolution",
        "Notifications & Menu Bar Status Indicators",
    ]),
    ("3. Automated Soundtracks & Studio Workflows", [
        "Flow Auto-Push & Sleep / Offline Resilience",
        "Flow Vibe Archetypes & Rolling Retention",
        "Picks & Personal Mixes",
        "Fit Workout Soundtracks (Hevy)",
        "Crate Digger Discovery",
    ]),
    ("4. Curation Engines & Acoustic Science", [
        "AI Curators, Local LLMs & Zero-Key Fallback",
        "Curation Methods & Strategies",
        "Acoustic Loudness (LUFS) & Bayesian Skip Filtering",
    ]),
    ("5. Remote Web, Docker & Security", [
        "Remote Web Access & Pairing",
        "Security, Vault & Backups",
    ]),
    ("6. Customization, Export & Reference", [
        "Theme Studio, Appearance & Clock Format",
        "Apple Music, Playlisty & Native M3U8 Export",
        "Diagnostics, Health Checks & Logs",
        "Keyboard Shortcuts & Quick Actions",
    ]),
]

SHORTCUTS_TITLE = "Keyboard Shortcuts & Quick Actions"
EXCLUDED_CARDS = {"biometricsCard"}

CARD_ORDER_RE = re.compile(r"if\s+shows\(\.\w+\)\s*\{\s*(\w+)\.id\(")
VAR_START_RE = re.compile(r"^\s*(?:private\s+)?var\s+(\w+):\s*some\s+View\s*\{")


def _unescape_swift_string(raw: str) -> str:
    out: List[str] = []
    i = 0
    while i < len(raw):
        if raw[i] == "\\" and i + 1 < len(raw):
            nxt = raw[i + 1]
            if nxt == "n":
                out.append("\n")
            elif nxt == "t":
                out.append("  ")
            elif nxt == '"':
                out.append('"')
            elif nxt == "\\":
                out.append("\\")
            else:
                out.append(nxt)
            i += 2
        else:
            out.append(raw[i])
            i += 1
    return "".join(out)


def _extract_quoted_arg(block: str, start_idx: int) -> Tuple[str, int]:
    """Extracts a Swift string literal starting at `"` and returns (unescaped, end_idx)."""
    assert block[start_idx] == '"'
    i = start_idx + 1
    buf: List[str] = []
    while i < len(block):
        ch = block[i]
        if ch == "\\" and i + 1 < len(block):
            buf.append(ch)
            buf.append(block[i + 1])
            i += 2
            continue
        if ch == '"':
            return _unescape_swift_string("".join(buf)), i + 1
        buf.append(ch)
        i += 1
    return _unescape_swift_string("".join(buf)), i


def _parse_named_args(call_text: str, arg_names: Tuple[str, ...]) -> Dict[str, str]:
    found: Dict[str, str] = {}
    for name in arg_names:
        m = re.search(rf'\b{name}\s*:\s*"', call_text)
        if m:
            val, _ = _extract_quoted_arg(call_text, m.end() - 1)
            found[name] = val
    return found


def _extract_call_blocks(text: str, func_name: str) -> List[str]:
    """Finds `func_name(...)` balanced-paren call blocks."""
    results: List[str] = []
    idx = 0
    pat = re.compile(rf"\b{re.escape(func_name)}\s*\(")
    while True:
        m = pat.search(text, idx)
        if not m:
            break
        start = m.end() - 1
        depth = 0
        in_str = False
        i = start
        while i < len(text):
            ch = text[i]
            if in_str:
                if ch == "\\" and i + 1 < len(text):
                    i += 2
                    continue
                if ch == '"':
                    in_str = False
            else:
                if ch == '"':
                    in_str = True
                elif ch == "(":
                    depth += 1
                elif ch == ")":
                    depth -= 1
                    if depth == 0:
                        results.append(text[start + 1 : i])
                        idx = i + 1
                        break
            i += 1
        else:
            break
    return results


def _split_cards(swift_text: str) -> Dict[str, str]:
    cards: Dict[str, str] = {}
    lines = swift_text.splitlines()
    cur_name: Optional[str] = None
    cur_lines: List[str] = []
    for line in lines:
        m = VAR_START_RE.match(line)
        if m and m.group(1).endswith("Card"):
            if cur_name:
                cards[cur_name] = "\n".join(cur_lines)
            cur_name = m.group(1)
            cur_lines = [line]
        elif cur_name is not None:
            cur_lines.append(line)
    if cur_name:
        cards[cur_name] = "\n".join(cur_lines)
    return cards


def _sanitize_public_copy(text: str) -> str:
    text = text.replace(
        "readiness.equilibrium.csv. Equilibrium writes one automatically; an Apple Shortcut or any script can write others.",
        "readiness.apple_health.csv (for example via an Apple Shortcut or custom script).",
    )
    text = text.replace("Equilibrium, Shortcuts, scripts", "Apple Health, Shortcuts, scripts")
    text = text.replace("Apple Health, Oura Ring & Equilibrium Integration", "Apple Health & Oura Ring Readiness")
    return text


def _slugify(title: str) -> str:
    s = title.lower()
    s = re.sub(r"[^a-z0-9\s-]", "", s)
    return s.strip().replace(" ", "-")


def _render_section_rows(sec_title: str, rows: List[Tuple[str, str, str]], lines: List[str]) -> None:
    if sec_title == SHORTCUTS_TITLE:
        lines.extend(["| Shortcut | Action | Details |", "|---|---|---|"])
        for num, rtitle, rdetail in rows:
            detail_flat = " ".join(p.strip() for p in rdetail.split("\n") if p.strip())
            lines.append(f"| `{num}` | **{rtitle}** | {detail_flat} |")
        lines.append("")
        return

    for _num, rtitle, rdetail in rows:
        if rtitle:
            lines.append(f"#### {rtitle}")
        for para in rdetail.split("\n"):
            para = para.strip()
            if para:
                lines.append(para)
        lines.append("")


def generate_markdown() -> str:
    combined = "\n".join(p.read_text(encoding="utf-8") for p in SWIFT_SOURCES)
    order = CARD_ORDER_RE.findall(combined)
    cards_map: Dict[str, str] = {}
    for path in SWIFT_SOURCES:
        cards_map.update(_split_cards(path.read_text(encoding="utf-8")))

    ordered_names = [n for n in order if n in cards_map] + [n for n in cards_map if n not in order]

    by_title: Dict[str, Dict[str, object]] = {}
    for name in ordered_names:
        if name in EXCLUDED_CARDS:
            continue
        block = cards_map[name]
        card_calls = _extract_call_blocks(block, "SettingsBubbleCard")
        if not card_calls:
            continue
        meta = _parse_named_args(card_calls[0], ("title", "subtitle"))
        title = _sanitize_public_copy(meta.get("title", name))
        subtitle = _sanitize_public_copy(meta.get("subtitle", ""))

        rows: List[Tuple[str, str, str]] = []
        for rc in _extract_call_blocks(block, "helpStepRow"):
            rargs = _parse_named_args(rc, ("number", "title", "detail"))
            if rargs.get("title") or rargs.get("detail"):
                rows.append((
                    rargs.get("number", "•"),
                    _sanitize_public_copy(rargs.get("title", "")),
                    _sanitize_public_copy(rargs.get("detail", "")),
                ))

        by_title[title] = {"title": title, "subtitle": subtitle, "rows": rows}

    grouped_chapters: List[Tuple[str, List[Dict[str, object]]]] = []
    seen_titles = set()
    for chap_name, sec_titles in CHAPTERS:
        secs: List[Dict[str, object]] = []
        for st in sec_titles:
            if st in by_title and st not in seen_titles:
                secs.append(by_title[st])
                seen_titles.add(st)
        if secs:
            grouped_chapters.append((chap_name, secs))

    leftovers = [v for k, v in by_title.items() if k not in seen_titles]
    if leftovers:
        grouped_chapters.append(("Additional Topics", leftovers))

    lines: List[str] = [
        "<!-- Auto-generated from mac_companion/Sources/Cadence/Settings/HelpAndSetupGuideView*.swift by scripts/generate_feature_guide.py -->",
        "# Continuum Feature & Setup Guide",
        "",
        "This reference mirrors Continuum's built-in **Help & Setup Guide** (`Settings › Help & Setup Guide`) and is refreshed automatically whenever the app is built.",
        "",
        "## Contents",
        "",
    ]
    for chap_name, secs in grouped_chapters:
        lines.append(f"- **[{chap_name}](#{_slugify(chap_name)})**")
        for sec in secs:
            t = str(sec["title"])
            lines.append(f"  - [{t}](#{_slugify(t)})")
    lines.append("")

    for chap_name, secs in grouped_chapters:
        lines.extend(["---", "", f"## {chap_name}", ""])
        for sec in secs:
            t = str(sec["title"])
            sub = str(sec["subtitle"])
            rows = sec["rows"]
            lines.extend([f"### {t}", ""])
            if sub:
                lines.extend([f"*{sub}*", ""])
            for img_rel, alt in SECTION_IMAGES.get(t, []):
                lines.extend([f"![{alt}]({img_rel})", ""])
            _render_section_rows(t, rows, lines)  # type: ignore[arg-type]

    return "\n".join(lines).rstrip() + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate or check docs/FEATURE_GUIDE.md from built-in Swift Help.")
    parser.add_argument("--check", action="store_true", help="Exit non-zero if docs/FEATURE_GUIDE.md is out of sync.")
    args = parser.parse_args()

    rendered = generate_markdown()
    if args.check:
        if not OUT_PATH.exists():
            print(f"Missing {OUT_PATH}", file=sys.stderr)
            return 1
        current = OUT_PATH.read_text(encoding="utf-8")
        if current != rendered:
            print(f"{OUT_PATH} is out of sync with HelpAndSetupGuideView*.swift. Run: python3 scripts/generate_feature_guide.py", file=sys.stderr)
            return 1
        print("docs/FEATURE_GUIDE.md is in sync.")
        return 0

    OUT_PATH.write_text(rendered, encoding="utf-8")
    print(f"Wrote {OUT_PATH} ({len(rendered.splitlines())} lines)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
