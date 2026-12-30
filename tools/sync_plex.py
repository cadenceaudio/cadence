#!/usr/bin/env python3
"""
Sync script for Cadence: Ingests all tracks from your Plex Music Library
directly into local SQLite cache with zero external dependencies.
"""
import sys
import os
import time

# Ensure src modules are discoverable
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

import config
import plex_client
import library_db

def sync_library(verbose=True):
    start_t = time.time()
    sec_id = config.PLEX_MUSIC_SECTION_ID
    if not sec_id:
        print("❌ Error: PLEX_MUSIC_SECTION_ID is not configured. Run 'python3 setup_wizard.py' first.")
        return False

    print(f"🔄 Connecting to Plex Server at {config.PLEX_URL}...")
    conn_res = plex_client.test_connection()
    if not conn_res.get("success"):
        print(f"❌ Connection failed: {conn_res.get('error')}")
        return False

    print(f"✅ Connected to '{conn_res.get('server_name')}'. Ingesting tracks from Section #{sec_id}...")
    library_db.init_db()

    total_ingested = 0
    batch_num = 1

    try:
        for batch, total_size in plex_client.fetch_all_tracks(section_id=sec_id, batch_size=2000):
            library_db.upsert_tracks_batch(batch)
            total_ingested += len(batch)
            pct = min(100.0, round((total_ingested / total_size * 100), 1)) if total_size else 100
            if verbose:
                print(f"   Indexed {total_ingested:,} / {total_size:,} tracks ({pct}%)...", end="\r", flush=True)
            batch_num += 1

        library_db.rebuild_fts_index()

        print(f"🎵 Hydrating stream acoustic telemetry (LUFS, LRA, Skips)...")
        library_db.hydrate_library_streams(verbose=verbose)

        library_db.update_sync_watermark(
            section_id=sec_id,
            last_sync_epoch=int(time.time()),
            is_full=True,
            total_tracks=total_ingested,
        )

        elapsed = round(time.time() - start_t, 2)
        print(f"\n🎉 Successfully indexed {total_ingested:,} tracks in {elapsed}s.")
        
        stats = library_db.get_library_stats()
        print(f"📊 Library Summary:")
        print(f"   • Total Tracks:       {stats['total_tracks']:,}")
        print(f"   • Total Albums:       {stats.get('total_albums', 0):,}")
        print(f"   • Unique Artists:     {stats['total_artists']:,}")
        print(f"   • Track Genres:       {stats.get('genre_tracks', 0):,} ({stats.get('genre_coverage_pct', 0.0)}%)")
        print(f"   • Album Genres:       {stats.get('genre_albums', 0):,} ({stats.get('album_genre_coverage_pct', 0.0)}%)")
        print(f"   • Mood Coverage:      {stats.get('mood_tracks', 0):,} ({stats.get('mood_coverage_pct', 0.0)}%)")
        print(f"   • Sonic Analyzed:     {stats['sonic_tracks']:,} ({stats['sonic_coverage_pct']}%)")
        print(f"   • Loudness Analyzed:  {stats.get('loudness_tracks', 0):,} ({stats.get('loudness_coverage_pct', 0.0)}%)")
        print(f"   • Skipped Tracks:     {stats.get('skipped_tracks', 0):,}")
        print(f"   • Total Music Hours:  {stats['total_hours']:,} hrs")
        return True
    except Exception as e:
        print(f"\n❌ Ingest failed: {e}")
        return False

if __name__ == "__main__":
    sync_library()
