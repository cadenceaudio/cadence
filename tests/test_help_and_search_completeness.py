"""Contract test ensuring Help & Settings Search always cover every HelpTopic, StudioSection, and MusicSourceSubTab."""
import os
import re
import unittest

import config


SWIFT_ROOT = os.path.join(config.PROJECT_DIR, "mac_companion", "Sources", "Cadence")
HELP_SHEET_FILE = os.path.join(SWIFT_ROOT, "Components", "HelpSheetButton.swift")
STUDIO_SECTION_FILE = os.path.join(SWIFT_ROOT, "StudioSection.swift")
MUSIC_CONTAINER_FILE = os.path.join(SWIFT_ROOT, "Settings", "MusicSourcesSyncContainerView.swift")
SEARCH_INDEX_FILE = os.path.join(SWIFT_ROOT, "Settings", "SettingsSearchIndex.swift")
HELP_GUIDE_FILE = os.path.join(SWIFT_ROOT, "Settings", "HelpAndSetupGuideView.swift")


def _read(path):
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def _parse_help_topics(src):
    m = re.search(r"public enum HelpTopic:[^\{]*\{(.*?)\n\}", src, re.DOTALL)
    if not m:
        return set()
    body = m.group(1)
    case_line = re.search(r"^\s*case\s+([^\n]+)", body, re.MULTILINE)
    if not case_line:
        return set()
    return {tok.strip() for tok in case_line.group(1).split(",") if tok.strip()}


def _parse_help_topic_keywords(src):
    keywords = {}
    m = re.search(r"public var searchKeywords:\s*String\s*\{(.*?)\n\s*\}", src, re.DOTALL)
    if not m:
        return keywords
    for case_m in re.finditer(r'case\s+\.(\w+):\s*\n\s*return\s+"([^"]+)"', m.group(1)):
        keywords[case_m.group(1)] = case_m.group(2)
    return keywords


def _parse_enum_cases(src, enum_name):
    m = re.search(rf"public enum {enum_name}:[^\{{\n]*\{{(.*?)(?:\n\s*public var|\n\}})", src, re.DOTALL)
    if not m:
        return set()
    return set(re.findall(r"^\s*case\s+(\w+)\s*=", m.group(1), re.MULTILINE))


def _matches_token(token, haystack):
    if token in haystack:
        return True
    if token.endswith("s") and len(token) > 3 and token[:-1] in haystack:
        return True
    return (token + "s") in haystack


class TestHelpAndSearchCompleteness(unittest.TestCase):
    def test_every_help_topic_has_guide_card_and_search_entry(self):
        help_sheet_src = _read(HELP_SHEET_FILE)
        help_guide_src = _read(HELP_GUIDE_FILE)
        search_src = _read(SEARCH_INDEX_FILE)

        topics = _parse_help_topics(help_sheet_src)
        self.assertGreaterEqual(len(topics), 13)

        for topic in sorted(topics):
            self.assertIn(
                f".id(HelpTopic.{topic})",
                help_guide_src,
                f"HelpTopic.{topic} is missing a card with .id(HelpTopic.{topic}) in HelpAndSetupGuideView.swift",
            )
            self.assertRegex(
                search_src,
                rf"helpTopic:\s*\.{re.escape(topic)}\b",
                f"HelpTopic.{topic} is missing a SettingsSearchIndex entry with helpTopic: .{topic}",
            )

    def test_every_studio_section_and_music_subtab_is_indexed(self):
        studio_sections = _parse_enum_cases(_read(STUDIO_SECTION_FILE), "StudioSection")
        music_subtabs = _parse_enum_cases(_read(MUSIC_CONTAINER_FILE), "MusicSourceSubTab")
        search_src = _read(SEARCH_INDEX_FILE)

        self.assertGreaterEqual(len(studio_sections), 9)
        self.assertEqual(music_subtabs, {"servers", "graphs", "routing"})

        for sec in sorted(studio_sections):
            self.assertRegex(
                search_src,
                rf"section:\s*\.{re.escape(sec)}\b",
                f"StudioSection.{sec} has no entry in SettingsSearchIndex.swift",
            )
        for sub in sorted(music_subtabs):
            self.assertRegex(
                search_src,
                rf"musicSubTab:\s*\.{re.escape(sub)}\b",
                f"MusicSourceSubTab.{sub} has no entry in SettingsSearchIndex.swift",
            )

    def test_essential_user_queries_return_results(self):
        help_keywords = _parse_help_topic_keywords(_read(HELP_SHEET_FILE))
        search_src = _read(SEARCH_INDEX_FILE)

        # Extract every .init(...) entry from SettingsSearchIndex.swift and resolve HelpTopic.<case>.searchKeywords
        entries = []
        for m in re.finditer(r"\.init\((.*?)\)", search_src, re.DOTALL):
            blob = m.group(1)
            resolved = re.sub(
                r"HelpTopic\.(\w+)\.searchKeywords",
                lambda km: f'"{help_keywords.get(km.group(1), "")}"',
                blob,
            )
            strings = re.findall(r'"([^"]*)"', resolved)
            entries.append(" ".join(strings).lower())

        required_queries = [
            "rating",
            "ratings",
            "conflict",
            "scrobble",
            "oura",
            "whoop",
            "jellyfin",
            "audiomuse",
            "backup",
            "vault",
            "shortcut",
            "theme",
            "notification",
            "floating",
            "nudge",
        ]
        for query in required_queries:
            tokens = query.lower().split()
            matched = [e for e in entries if all(_matches_token(tok, e) for tok in tokens)]
            self.assertTrue(
                matched,
                f"SettingsSearchIndex returned 0 matches for '{query}'",
            )
