#!/usr/bin/env python3
"""
Interactive CLI & Flag-Based AI Playlist Generator for Cadence.
Allows you to generate, review, and push playlists to Plexamp directly from your terminal.
"""
import argparse
import json
import os
import sys

# Ensure src modules are discoverable
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

import config
import ai_dj
import library_db
import plex_client

PRESETS = {
    "exercise": "Upbeat, high-BPM driving electronic and rock exercise workout mix",
    "heavy": "Aggressive, heavy-hitting workout tracks with intense bass and drive",
    "tempo": "Steady rhythmic tempo run with consistent cadence and upbeat groove",
    "focus": "Deep focus, instrumental, ambient electronic and synthwave for coding and flow",
    "chill": "Mellow late-night chillout, downtempo, and acoustic warm vibes",
    "drive": "Sunset highway drive with indie rock and feel-good anthems",
}

def prompt_input(label, default=None):
    prompt_str = f"{label} [{default}]: " if default is not None else f"{label}: "
    try:
        val = input(prompt_str).strip()
    except EOFError:
        val = ""
    return val if val else default

def main():
    parser = argparse.ArgumentParser(description="Cadence AI Playlist Generator for Plexamp")
    parser.add_argument("--preset", choices=list(PRESETS.keys()), help="Quick vibe preset")
    parser.add_argument("--prompt", help="Natural language mood or theme prompt")
    parser.add_argument("--duration", type=int, default=45, help="Target playlist length in minutes (default 45)")
    parser.add_argument("--mode", choices=["hybrid", "pure_ai", "smart_local"], default="hybrid", help="Curation mode")
    parser.add_argument("--push", action="store_true", help="Automatically push generated playlist to Plex server")
    args = parser.parse_args()

    print("\n" + "=" * 65)
    print("  🎧 CADENCE: AI DJ PLAYLIST GENERATOR")
    print("=" * 65)

    stats = library_db.get_library_stats()
    if stats["total_tracks"] == 0:
        print("⚠️  No tracks indexed yet! Running initial sync from Plex...")
        import sync_plex
        if not sync_plex.sync_library():
            sys.exit(1)

    prompt = args.prompt
    if not prompt and args.preset:
        prompt = PRESETS[args.preset]

    if not prompt:
        print("\nSelect a vibe preset or enter a custom prompt:")
        print("  1) ⚡ Upbeat Exercise (High BPM workout arc)")
        print("  2) 🏋️ Heavy Lift / PR (Aggressive rock/electronic)")
        print("  3) 🏃 Tempo Run (Steady rhythmic cadence)")
        print("  4) 🧠 Deep Focus / Code (Ambient & synthwave)")
        print("  5) 🌙 Late Night Chill (Warm downtempo)")
        print("  6) ✍️  Custom Natural Language Prompt")
        
        choice = prompt_input("Select an option [1-6, default 1]", "1")
        mapping = {"1": "exercise", "2": "heavy", "3": "tempo", "4": "focus", "5": "chill"}
        if choice in mapping:
            prompt = PRESETS[mapping[choice]]
        else:
            prompt = prompt_input("Enter your playlist prompt", "High-energy workout mix")

    duration = args.duration
    if not args.prompt and not args.preset:
        dur_str = prompt_input("Target duration in minutes", "45")
        try:
            duration = int(dur_str)
        except ValueError:
            duration = 45

    print(f"\n✨ Calling AI DJ for prompt: '{prompt}' ({duration} mins)...")
    res = ai_dj.generate_ai_playlist(prompt, duration_minutes=duration, curation_mode=args.mode)

    if not res.get("success"):
        print(f"❌ Failed: {res.get('error')}")
        sys.exit(1)

    print("\n" + "=" * 65)
    print(f"  🎶 STAGED PLAYLIST: {res['title']}")
    print("=" * 65)
    print(f"  • Rationale: {res['rationale']}")
    print(f"  • Runtime:   {res['duration_minutes']} mins ({res['track_count']} tracks)")
    print(f"  • Model:     {res['model']} ({res['elapsed_seconds']}s)\n")

    current_phase = None
    for idx, t in enumerate(res["tracks"], 1):
        if t["phase"] != current_phase:
            current_phase = t["phase"]
            phase_label = "WARM-UP" if current_phase == "warmup" else ("MAIN PEAK SET" if current_phase == "peak" else "COOL-DOWN")
            print(f"\n  [{phase_label}]")
        bridge_str = " (〰️ Sonic Bridge)" if t.get("is_sonic_bridge") else ""
        dur_min = (t['duration_ms'] // 1000) // 60
        dur_sec = (t['duration_ms'] // 1000) % 60
        print(f"   {idx:2d}. {t['artist']} - {t['title']} ({dur_min}:{dur_sec:02d}){bridge_str}")

    should_push = args.push
    if not should_push:
        ans = prompt_input("\nPush this playlist to Plex now? (y/n)", "y").lower()
        should_push = ans in ("y", "yes")

    if should_push:
        print("\n🚀 Pushing playlist to Plex Media Server...")
        rks = [t["rating_key"] for t in res["tracks"]]
        push_res = plex_client.create_audio_playlist(
            title=res["title"],
            rating_keys=rks,
            summary=res["rationale"],
        )
        if push_res.get("success"):
            print(f"🎉 Playlist '{push_res['title']}' created successfully!")
            print(f"   Open in Browser: {push_res.get('web_url')}")
            print(f"   (Available immediately on your local Plex server!)")
        else:
            print(f"❌ Failed to push playlist: {push_res.get('error')}")

if __name__ == "__main__":
    main()
