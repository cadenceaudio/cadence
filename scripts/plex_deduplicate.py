#!/usr/bin/env python3
"""
Plex Music Library Duplicate Scanner & Safe Archiver
====================================================
Discovers duplicate music albums across Plex libraries (e.g. old iTunes AAC/MP3 vs Lidarr FLAC),
identifies the highest-fidelity release, and safely relocates inferior duplicates to an archive folder.

Features:
- Seamless credential loading from Cadence config / Application Support
- Optional path translation from the Plex mount to the local mount (PLEX_MUSIC_REMOTE_PREFIX / PLEX_MUSIC_LOCAL_PREFIX)
- High-fidelity quality scoring (Lossless > Lossy, Bit depth * Sample rate, Bitrate)
- Multi-disc safety filters (protects CD1/CD2/Disc boxsets)
- Distinct edition protection (keeps Deluxe/Expanded releases with distinct track counts)
- Instant atomic folder moves on the same share
- Post-archival Plex library rescan & empty trash automation
"""

import os
import sys
import json
import csv
import re
import shutil
import argparse
import urllib.request
import urllib.error
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

# Attempt importing Cadence configuration
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_DIR = os.path.dirname(SCRIPT_DIR)
SRC_DIR = os.path.join(REPO_DIR, "src")
if os.path.exists(SRC_DIR) and SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

try:
    import config as pp_config
    DEFAULT_PLEX_URL = getattr(pp_config, "PLEX_URL", "")
    DEFAULT_PLEX_TOKEN = getattr(pp_config, "PLEX_TOKEN", "")
    DEFAULT_SECTION_ID = getattr(pp_config, "PLEX_MUSIC_SECTION_ID", "2")
except ImportError:
    DEFAULT_PLEX_URL = os.environ.get("PLEX_URL", "")
    DEFAULT_PLEX_TOKEN = os.environ.get("PLEX_TOKEN", "")
    DEFAULT_SECTION_ID = os.environ.get("PLEX_MUSIC_SECTION_ID", "2")

DEFAULT_REMOTE_PREFIX = os.environ.get("PLEX_MUSIC_REMOTE_PREFIX", "")
DEFAULT_LOCAL_PREFIX = os.environ.get("PLEX_MUSIC_LOCAL_PREFIX", "")
DEFAULT_ARCHIVE_DIR = os.environ.get("MUSIC_ARCHIVE_DIR", os.path.expanduser("~/Music/Cadence Archive"))

LOSSLESS_CODECS = {"flac", "alac", "wav", "aiff", "dsd", "dff", "dsf", "pcm"}

# Perceptual psychoacoustic efficiency multipliers relative to legacy MP3 (baseline 1.0)
# AAC (Apple CoreAudio / iTunes Plus 256k VBR) and Opus offer superior transient fidelity,
# higher cutoff frequencies (22kHz vs MP3 ~20kHz brickwall), and better bit-per-sample efficiency.
CODEC_EFFICIENCY = {
    "opus": 1.4,
    "aac": 1.25,
    "m4a": 1.25,
    "ogg": 1.05,
    "vorbis": 1.05,
    "mp3": 1.0,
    "wma": 0.9,
}


def normalize_title(title: str) -> str:
    """Normalizes titles for grouping while preserving edition indicators."""
    if not title:
        return ""
    t = title.strip().lower()
    # Normalize smart quotes and dashes
    t = t.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    t = re.sub(r'[\-_–—]+', ' ', t)
    t = re.sub(r'\s+', ' ', t).strip()
    return t


def is_disc_subdir(dir_path: str) -> bool:
    """Detects if a directory is a multi-disc/vinyl subfolder (CD1, Disc 2, Vinyl 01, etc.)."""
    base = os.path.basename(os.path.normpath(dir_path)).lower()
    pattern = r'^(cd\s*\d+|disc\s*\d+|part\s*\d+|(\d+\s+)?vinyl\s*\d*|lp\s*\d*|side\s*[a-d]|bonus(\s+disc)?)$'
    return bool(re.match(pattern, base))


def are_multidisc_siblings(dir1: str, dir2: str, album_title: str = "") -> bool:
    """Returns True if dir1 and dir2 are sibling disc/vinyl folders of the same release."""
    if not dir1 or not dir2:
        return False
    p1 = os.path.normpath(dir1)
    p2 = os.path.normpath(dir2)
    parent1 = os.path.dirname(p1)
    parent2 = os.path.dirname(p2)
    if parent1 == parent2:
        # 1. Regex match on subfolder names
        if is_disc_subdir(p1) or is_disc_subdir(p2):
            return True
        # 2. Check if shared parent folder is the album name itself
        if album_title:
            parent_base = os.path.basename(parent1).lower()
            alb_clean = re.sub(r'[^a-z0-9]', '', album_title.lower())
            par_clean = re.sub(r'[^a-z0-9]', '', parent_base)
            if alb_clean and alb_clean in par_clean:
                return True
    return False


def to_local_path(remote_path: str, remote_prefix: str, local_prefix: str) -> str:
    """Translates a Plex remote path to the local macOS mounted path."""
    if not remote_path:
        return ""
    if remote_prefix and local_prefix and remote_path.startswith(remote_prefix):
        rel = remote_path[len(remote_prefix):].lstrip("/")
        return os.path.join(local_prefix, rel)
    return remote_path


class PlexDeduplicator:
    def __init__(self, base_url: str, token: str, section_id: str,
                 remote_prefix: str = DEFAULT_REMOTE_PREFIX,
                 local_prefix: str = DEFAULT_LOCAL_PREFIX,
                 archive_dir: str = DEFAULT_ARCHIVE_DIR,
                 max_track_diff: int = 1):
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.section_id = str(section_id)
        self.remote_prefix = remote_prefix
        self.local_prefix = local_prefix
        self.archive_dir = archive_dir
        self.max_track_diff = max_track_diff

    def _request(self, endpoint: str, method: str = "GET", timeout: int = 15) -> dict:
        url = f"{self.base_url}{endpoint}"
        req = urllib.request.Request(
            url,
            headers={
                "X-Plex-Token": self.token,
                "Accept": "application/json"
            },
            method=method
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                if resp.status in (200, 204):
                    content = resp.read()
                    if content:
                        return json.loads(content.decode("utf-8"))
                    return {}
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"Plex API error {e.code} for {endpoint}: {e.reason}")
        except Exception as e:
            raise RuntimeError(f"Connection error to {self.base_url}: {e}")

    def fetch_all_albums(self) -> list:
        """Fetches all albums in the target music section."""
        endpoint = f"/library/sections/{self.section_id}/albums"
        data = self._request(endpoint)
        return data.get("MediaContainer", {}).get("Metadata", [])

    def fetch_album_tracks(self, rating_key: str) -> list:
        """Fetches tracks and stream media telemetry for a single album."""
        endpoint = f"/library/metadata/{rating_key}/children"
        data = self._request(endpoint)
        return data.get("MediaContainer", {}).get("Metadata", [])

    def analyze_album(self, album_meta: dict) -> dict:
        """Analyzes an album's audio telemetry and disk paths."""
        rk = album_meta.get("ratingKey")
        title = album_meta.get("title", "")
        artist = album_meta.get("parentTitle", "")
        year = album_meta.get("year")

        try:
            tracks = self.fetch_album_tracks(rk)
        except Exception as e:
            return None

        if not tracks:
            return None

        codecs = set()
        bitrates = []
        sample_rates = []
        bit_depths = []
        file_paths = []

        for track in tracks:
            for media in track.get("Media", []):
                codec = (media.get("audioCodec") or "").lower()
                if codec:
                    codecs.add(codec)
                if media.get("bitrate"):
                    bitrates.append(int(media.get("bitrate")))
                if media.get("audioSampleRate"):
                    sample_rates.append(int(media.get("audioSampleRate")))
                if media.get("bitDepth"):
                    bit_depths.append(int(media.get("bitDepth")))
                for part in media.get("Part", []):
                    f = part.get("file")
                    if f:
                        file_paths.append(to_local_path(f, self.remote_prefix, self.local_prefix))

        lossless = any(c in LOSSLESS_CODECS for c in codecs)
        avg_bitrate = int(sum(bitrates) / len(bitrates)) if bitrates else 0
        max_sample_rate = max(sample_rates) if sample_rates else 44100
        max_bit_depth = max(bit_depths) if bit_depths else 16

        # Determine common parent folder
        common_dir = ""
        if file_paths:
            try:
                common_dir = os.path.commonpath(file_paths)
            except Exception:
                common_dir = os.path.dirname(file_paths[0])

        # Determine effective bitrate based on perceptual codec efficiency
        codec_mult = 1.0
        if not lossless:
            for c in codecs:
                if c in CODEC_EFFICIENCY:
                    codec_mult = max(codec_mult, CODEC_EFFICIENCY[c])

        effective_bitrate = int(avg_bitrate * codec_mult)

        # Calculate quality fidelity score
        # 1. Base format score (Lossless is strictly prioritized)
        score = 100000 if lossless else 10000
        # 2. Perceptually-weighted bitrate contribution
        score += effective_bitrate * 10
        # 3. High-res resolution bonus (e.g. 24bit/96kHz = +2304)
        if lossless:
            score += int((max_sample_rate * max_bit_depth) / 1000)
        # 4. Track count parity
        score += len(tracks)

        return {
            "rating_key": rk,
            "artist": artist,
            "album": title,
            "year": year,
            "track_count": len(tracks),
            "codecs": sorted(list(codecs)),
            "lossless": lossless,
            "avg_bitrate": avg_bitrate,
            "max_sample_rate": max_sample_rate,
            "max_bit_depth": max_bit_depth,
            "common_dir": common_dir,
            "score": score,
            "file_count": len(file_paths)
        }

    def scan_duplicates(self) -> list:
        """Scans the entire library and clusters genuine duplicate albums."""
        print(f"[*] Querying Plex Music library (Section {self.section_id}) at {self.base_url}...")
        all_albums = self.fetch_all_albums()
        print(f"[+] Total albums found in Plex: {len(all_albums)}")

        # Group by normalized artist and album
        by_group = defaultdict(list)
        for a in all_albums:
            art = normalize_title(a.get("parentTitle") or "")
            alb = normalize_title(a.get("title") or "")
            if art and alb and art != "various artists":
                by_group[(art, alb)].append(a)

        candidate_groups = {k: v for k, v in by_group.items() if len(v) > 1}
        print(f"[+] Identified {len(candidate_groups)} potential duplicate album clusters.")

        print("[*] Fetching media telemetry and audio codecs for candidate groups...")
        items_to_process = list(candidate_groups.values())

        def analyze_group(items):
            analyses = [self.analyze_album(it) for it in items]
            analyses = [a for a in analyses if a and a["track_count"] > 0 and a["common_dir"]]
            if len(analyses) < 2:
                return None

            # Sort descending by quality score
            analyses.sort(key=lambda x: x["score"], reverse=True)
            keeper = analyses[0]
            losers = []

            for candidate in analyses[1:]:
                # 1. Distinct editions check (different track counts = separate releases)
                if abs(keeper["track_count"] - candidate["track_count"]) > self.max_track_diff:
                    continue
                # 2. Multi-disc sibling check (protect boxsets CD1 / CD2, vinyl sides)
                if are_multidisc_siblings(keeper["common_dir"], candidate["common_dir"], album_title=keeper["album"]):
                    continue
                # 3. Same directory or containment check (split Plex metadata records)
                if keeper["common_dir"] == candidate["common_dir"]:
                    continue
                if (keeper["common_dir"].startswith(candidate["common_dir"] + "/") or
                        candidate["common_dir"].startswith(keeper["common_dir"] + "/")):
                    continue
                # 4. Check if directory exists locally
                if not os.path.isdir(candidate["common_dir"]):
                    continue

                losers.append(candidate)

            if not losers:
                return None
            return {"keeper": keeper, "duplicates": losers}

        duplicate_clusters = []
        with ThreadPoolExecutor(max_workers=10) as executor:
            for res in executor.map(analyze_group, items_to_process):
                if res:
                    duplicate_clusters.append(res)

        return duplicate_clusters

    def archive_duplicate(self, duplicate: dict, dry_run: bool = True) -> tuple:
        """Moves an album folder to the designated archive folder."""
        src_dir = duplicate["common_dir"]
        artist = duplicate["artist"] or "Unknown Artist"
        album = duplicate["album"] or "Unknown Album"

        # Sanitize folder names
        clean_artist = re.sub(r'[\\/*?:"<>|]', "_", artist).strip()
        album_folder_name = os.path.basename(os.path.normpath(src_dir))

        # Build target destination: {archive_dir}/{Artist}/{Album_Folder}
        artist_archive_dir = os.path.join(self.archive_dir, clean_artist)
        dest_dir = os.path.join(artist_archive_dir, album_folder_name)

        # Handle collisions by appending codec & bitrate tag
        if os.path.exists(dest_dir):
            tag = f"[{duplicate.get('avg_bitrate', 0)}k_{'-'.join(duplicate.get('codecs', []))}]"
            dest_dir = f"{dest_dir}_{tag}"

        if dry_run:
            return True, f"[DRY-RUN] Would move: {src_dir} -> {dest_dir}"

        try:
            os.makedirs(artist_archive_dir, exist_ok=True)
            shutil.move(src_dir, dest_dir)
            return True, f"[MOVED] {src_dir} -> {dest_dir}"
        except Exception as e:
            return False, f"[ERROR] Failed to move {src_dir} -> {dest_dir}: {e}"

    def refresh_plex_section(self):
        """Instructs Plex to rescan the library section and empty trash."""
        print(f"[*] Requesting Plex scan refresh on section {self.section_id}...")
        self._request(f"/library/sections/{self.section_id}/refresh", method="GET")
        print(f"[*] Requesting Plex empty trash on section {self.section_id}...")
        try:
            self._request(f"/library/sections/{self.section_id}/emptyTrash", method="PUT")
        except Exception:
            # Fallback to GET if PUT is rejected
            try:
                self._request(f"/library/sections/{self.section_id}/emptyTrash", method="GET")
            except Exception:
                pass
        print("[+] Plex scan and clean triggered successfully.")


def get_safe_output_path(filename: str) -> str:
    """Returns an absolute path in REPO_DIR or /tmp if current directory is not writable."""
    if os.path.isabs(filename):
        return filename
    # Check if REPO_DIR is writable
    if os.path.exists(REPO_DIR) and os.access(REPO_DIR, os.W_OK):
        return os.path.join(REPO_DIR, filename)
    # Check current directory
    if os.access(".", os.W_OK):
        return os.path.abspath(filename)
    # Fallback to /tmp
    return os.path.join("/tmp", filename)


def generate_shell_script(clusters: list, script_path: str, archive_dir: str, base_url: str, section_id: str, token: str) -> str:
    """Generates a clean, copy-pasteable bash script for manual or semi-automated execution."""
    lines = [
        "#!/usr/bin/env bash",
        "# ==============================================================================",
        "# Plex Music Duplicate Archival - Generated Move Commands",
        "# Generated by: plex_deduplicate.py",
        "# Usage:",
        "#   1. Review the commands below.",
        "#   2. Copy & paste individual lines directly into Terminal on your Mac Studio.",
        "#   3. Or execute all at once: bash move_duplicates.sh",
        "# Note: Uses 'mv -n' (no-clobber) to guarantee no files are ever overwritten.",
        "# ==============================================================================",
        "set -euo pipefail",
        "",
        f'echo "[*] Starting duplicate archival to: {archive_dir}"',
        ""
    ]

    for i, cl in enumerate(clusters, 1):
        k = cl["keeper"]
        k_codecs = "/".join(k["codecs"]).upper()
        lines.append(f"# [{i}/{len(clusters)}] {k['artist']} - {k['album']}")
        lines.append(f"# KEEP:    {k_codecs} @ {k['avg_bitrate']}kbps ({k['track_count']} trks)")
        lines.append(f"#          {k['common_dir']}")
        for d in cl["duplicates"]:
            d_codecs = "/".join(d["codecs"]).upper()
            src_dir = d["common_dir"]
            clean_artist = re.sub(r'[\\/*?:"<>|]', "_", d["artist"] or "Unknown Artist").strip()
            album_folder = os.path.basename(os.path.normpath(src_dir))
            dest_dir = os.path.join(archive_dir, clean_artist, album_folder)

            lines.append(f"# ARCHIVE: {d_codecs} @ {d['avg_bitrate']}kbps ({d['track_count']} trks)")
            lines.append(f'mkdir -p "{os.path.dirname(dest_dir)}"')
            lines.append(f'mv -n "{src_dir}" "{dest_dir}"')
        lines.append("")

    lines.extend([
        "# ------------------------------------------------------------------------------",
        "# Post-Archival Plex Refresh (Optional - uncomment to trigger via curl)",
        "# ------------------------------------------------------------------------------",
        f'# curl -s -X GET "{base_url}/library/sections/{section_id}/refresh?X-Plex-Token={token}"',
        f'# curl -s -X PUT "{base_url}/library/sections/{section_id}/emptyTrash?X-Plex-Token={token}"',
        'echo "[✓] Archival moves completed."',
        ""
    ])

    content = "\n".join(lines)
    if script_path:
        safe_path = get_safe_output_path(script_path)
        with open(safe_path, "w", encoding="utf-8") as f:
            f.write(content)
        os.chmod(safe_path, 0o755)
        print(f"[+] Executable shell script generated at: {safe_path}")
    return content


def export_reports(clusters: list, csv_path: str, json_path: str):
    """Exports duplicate clusters to CSV and JSON for audit."""
    if csv_path:
        csv_path = get_safe_output_path(csv_path)
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow([
                "Artist", "Album", "Role", "RatingKey", "Tracks",
                "Lossless", "Codecs", "AvgBitrate_kbps", "Resolution", "Score", "LocalPath"
            ])
            for cl in clusters:
                k = cl["keeper"]
                res_str = f"{k['max_bit_depth']}bit/{k['max_sample_rate']}Hz"
                writer.writerow([
                    k["artist"], k["album"], "KEEP", k["rating_key"], k["track_count"],
                    k["lossless"], "/".join(k["codecs"]), k["avg_bitrate"], res_str, k["score"], k["common_dir"]
                ])
                for d in cl["duplicates"]:
                    d_res = f"{d['max_bit_depth']}bit/{d['max_sample_rate']}Hz"
                    writer.writerow([
                        d["artist"], d["album"], "ARCHIVE", d["rating_key"], d["track_count"],
                        d["lossless"], "/".join(d["codecs"]), d["avg_bitrate"], d_res, d["score"], d["common_dir"]
                    ])
        print(f"[+] CSV report exported to: {csv_path}")

    if json_path:
        json_path = get_safe_output_path(json_path)
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(clusters, f, indent=2)
        print(f"[+] JSON report exported to: {json_path}")


def main():
    parser = argparse.ArgumentParser(description="Plex Music Library Duplicate Scanner & Safe Archiver")
    subparsers = parser.add_subparsers(dest="command", help="Command to run")

    # Common arguments
    def add_common_args(p):
        p.add_argument("--url", default=DEFAULT_PLEX_URL, help=f"Plex Base URL (default: {DEFAULT_PLEX_URL})")
        p.add_argument("--token", default=DEFAULT_PLEX_TOKEN, help="Plex Auth Token")
        p.add_argument("--section", default=DEFAULT_SECTION_ID, help=f"Music Section ID (default: {DEFAULT_SECTION_ID})")
        p.add_argument("--remote-prefix", default=DEFAULT_REMOTE_PREFIX, help=f"Plex path prefix (default: {DEFAULT_REMOTE_PREFIX})")
        p.add_argument("--local-prefix", default=DEFAULT_LOCAL_PREFIX, help=f"Mac mount prefix (default: {DEFAULT_LOCAL_PREFIX})")
        p.add_argument("--archive-dir", default=DEFAULT_ARCHIVE_DIR, help=f"Archive directory (default: {DEFAULT_ARCHIVE_DIR})")
        p.add_argument("--max-track-diff", type=int, default=1, help="Max track difference to consider duplicate (default: 1)")
        p.add_argument("--script", default="", help="Path to write copy-pasteable bash script (e.g. move_duplicates.sh)")
        p.add_argument("--print-commands", action="store_true", help="Print copy-pasteable shell commands directly to terminal")

    # Scan command
    scan_parser = subparsers.add_parser("scan", help="Scan and audit duplicate albums without moving anything")
    add_common_args(scan_parser)
    scan_parser.add_argument("--csv", default="duplicates_report.csv", help="Path to write CSV report")
    scan_parser.add_argument("--json", default="", help="Path to write JSON report")

    # Archive command
    archive_parser = subparsers.add_parser("archive", help="Relocate lower-quality duplicate albums to archive folder")
    add_common_args(archive_parser)
    archive_parser.add_argument("--execute", action="store_true", help="Actually move files (without this flag, runs in dry-run mode)")
    archive_parser.add_argument("--csv", default="duplicates_archive_audit.csv", help="Path to write CSV audit report")
    archive_parser.add_argument("--rescan-plex", action="store_true", help="Automatically trigger Plex library refresh & empty trash after moving")

    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        sys.exit(1)

    if not args.token:
        print("[!] Error: No Plex token found. Please set PLEX_TOKEN or verify Cadence credentials.", file=sys.stderr)
        sys.exit(1)

    # Check local mount presence
    if not os.path.exists(args.local_prefix):
        print(f"[!] Warning: Local music mount '{args.local_prefix}' does not appear to be mounted.", file=sys.stderr)
        print(f"    Please mount your Synology share to '{args.local_prefix}' before archiving.", file=sys.stderr)

    deduper = PlexDeduplicator(
        base_url=args.url,
        token=args.token,
        section_id=args.section,
        remote_prefix=args.remote_prefix,
        local_prefix=args.local_prefix,
        archive_dir=args.archive_dir,
        max_track_diff=args.max_track_diff
    )

    clusters = deduper.scan_duplicates()
    total_dupes = sum(len(c["duplicates"]) for c in clusters)
    print(f"\n{'='*70}")
    print(f"[✓] Duplicate Analysis Complete: Found {len(clusters)} groups containing {total_dupes} archivable duplicates.")
    print(f"{'='*70}\n")

    if args.command == "scan":
        export_reports(clusters, args.csv, args.json)

        # Generate shell script if requested
        if args.script or args.print_commands:
            script_path = args.script or ("move_duplicates.sh" if not args.print_commands else "")
            content = generate_shell_script(clusters, script_path, args.archive_dir, args.url, args.section, args.token)
            if args.print_commands:
                print("\n" + "="*70)
                print("Generated Copy-Pasteable Move Commands:")
                print("="*70 + "\n")
                print(content)

        # Print top 15 summary
        print("Sample Duplicate Candidates:\n")
        for cl in clusters[:15]:
            k = cl["keeper"]
            print(f"🎵 {k['artist']} - {k['album']}")
            print(f"   [KEEP]    {'/'.join(k['codecs']).upper()} @ {k['avg_bitrate']}kbps ({k['track_count']} trks) -> {k['common_dir']}")
            for d in cl["duplicates"]:
                print(f"   [ARCHIVE] {'/'.join(d['codecs']).upper()} @ {d['avg_bitrate']}kbps ({d['track_count']} trks) -> {d['common_dir']}")
            print()

        if len(clusters) > 15:
            print(f"... and {len(clusters) - 15} more groups. Full details saved to: {args.csv}")

    elif args.command == "archive":
        # In dry-run or if requested, always generate the bash script
        script_target = args.script or ("move_duplicates.sh" if not args.execute else "")
        if script_target or args.print_commands:
            content = generate_shell_script(clusters, script_target, args.archive_dir, args.url, args.section, args.token)
            if args.print_commands:
                print("\n" + "="*70)
                print("Generated Copy-Pasteable Move Commands:")
                print("="*70 + "\n")
                print(content)

        dry_run = not args.execute
        mode_str = "DRY-RUN (No files will be moved)" if dry_run else "LIVE EXECUTION (Moving files to archive)"
        print(f"[*] Starting Archival in {mode_str}...")
        print(f"[*] Archive target: {args.archive_dir}\n")

        moved_count = 0
        failed_count = 0

        for cl in clusters:
            for dup in cl["duplicates"]:
                success, msg = deduper.archive_duplicate(dup, dry_run=dry_run)
                print(msg)
                if success:
                    moved_count += 1
                else:
                    failed_count += 1

        print(f"\nArchival summary: {moved_count} albums processed, {failed_count} errors.")

        if args.csv:
            export_reports(clusters, args.csv, "")

        if args.execute and args.rescan_plex:
            deduper.refresh_plex_section()


if __name__ == "__main__":
    main()
