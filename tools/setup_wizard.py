#!/usr/bin/env python3
"""
Interactive Setup & Onboarding Wizard for Cadence.
Guides you through:
  1. Plex Authentication (1-Click OAuth PIN or manual Token)
  2. Music Library Section discovery and selection
  3. AI Brain Configuration (Google AI Studio Gemini / Ollama) with live test connection
  4. Playlist Guardrails (Excluding live tracks, skits, holiday music, max managed playlists)
  5. Initial library sync
"""
import os
import signal
import sys
import time

def handle_interrupt(sig=None, frame=None):
    print("\n\n👋 Setup cancelled. Goodbye!\n", flush=True)
    try:
        sys.exit(0)
    except SystemExit:
        os._exit(0)

signal.signal(signal.SIGINT, handle_interrupt)

# Ensure src modules are discoverable
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

import config
import plex_client
import ai_dj
import library_db
import sync_plex

def prompt_input(label, default=None):
    prompt_str = f"{label} [{default}]: " if default is not None else f"{label}: "
    try:
        val = input(prompt_str).strip()
    except EOFError:
        val = ""
    return val if val else default

def print_section(title):
    print("\n" + "=" * 65)
    print(f"  {title}")
    print("=" * 65)

def main():
    print_section("CADENCE SMART SETUP & ONBOARDING WIZARD")
    print("Turn your Plex Music library into an intelligent, mood-driven AI DJ for Plexamp.")

    # Step 1: Plex Server Authentication
    print_section("STEP 1: PLEX MEDIA SERVER AUTHENTICATION")
    current_token = config.PLEX_TOKEN
    current_url = config.PLEX_URL

    if current_token and current_url:
        print(f"Current Plex Server: {current_url}")
        test_res = plex_client.test_connection(base_url=current_url, token=current_token)
        if test_res.get("success"):
            print(f"✅ Verified: Connected to '{test_res.get('server_name')}' (ID: {test_res.get('machine_identifier')})")
            change = prompt_input("Would you like to re-authenticate with a different account/server? (y/n)", "n").lower()
            if change != "y":
                # Skip to section selection
                pass
            else:
                current_token = None

    if not current_token:
        print("Choose login method:")
        print("  1) 🔑 1-Click Browser Login (Plex OAuth PIN - Recommended)")
        print("  2) 📝 Manual Entry (Enter PLEX_URL and PLEX_TOKEN directly)")
        auth_mode = prompt_input("Select login method [1-2, default 1]", "1")

        if auth_mode == "1":
            print("\n🔄 Generating Plex OAuth PIN...")
            pin_res = plex_client.start_pin_login()
            if pin_res.get("success"):
                auth_url = pin_res["auth_url"]
                pin_id = pin_res["pin_id"]
                print(f"\n👉 Please open this link in your browser to authorize Cadence:")
                print(f"   {auth_url}\n")
                
                # Attempt to open automatically on macOS
                os.system(f'open "{auth_url}" 2>/dev/null')

                print("Waiting for authorization (press Ctrl+C to cancel)...")
                token = None
                for _ in range(60):
                    time.sleep(2)
                    poll_res = plex_client.poll_pin_login(pin_id)
                    if poll_res.get("status") == "authorized":
                        token = poll_res.get("token")
                        break

                if token:
                    print("🎉 Authorization successful!")
                    config.set_env_variable("PLEX_TOKEN", token)
                    config.PLEX_TOKEN = token

                    # Discover servers
                    disc = plex_client.discover_servers(token)
                    servers = disc.get("servers", [])
                    if servers:
                        print(f"\nFound {len(servers)} Plex Server(s):")
                        for idx, s in enumerate(servers, 1):
                            print(f"  {idx}) {s['name']} ({s['uri']})")
                        s_choice = prompt_input("Select server number [1]", "1")
                        try:
                            selected = servers[int(s_choice) - 1]
                            config.set_env_variable("PLEX_URL", selected["uri"])
                            config.set_env_variable("PLEX_SERVER_NAME", selected["name"])
                            config.set_env_variable("PLEX_MACHINE_IDENTIFIER", selected["machine_identifier"])
                            config.PLEX_URL = selected["uri"]
                            config.PLEX_SERVER_NAME = selected["name"]
                            config.PLEX_MACHINE_IDENTIFIER = selected["machine_identifier"]
                        except Exception:
                            pass
                else:
                    print("⚠️  Authorization timed out. You can re-run setup or enter credentials manually.")
            else:
                print(f"⚠️  Could not start PIN session: {pin_res.get('error')}")

        if not config.PLEX_TOKEN:
            p_url = prompt_input("Enter Plex Server URL", current_url or "http://127.0.0.1:32400")
            p_token = prompt_input("Enter Plex Token (X-Plex-Token)")
            config.set_env_variable("PLEX_URL", p_url)
            config.set_env_variable("PLEX_TOKEN", p_token)
            config.PLEX_URL = p_url
            config.PLEX_TOKEN = p_token
            conn_res = plex_client.test_connection(base_url=p_url, token=p_token)
            if conn_res.get("success"):
                config.set_env_variable("PLEX_SERVER_NAME", conn_res["server_name"])
                config.set_env_variable("PLEX_MACHINE_IDENTIFIER", conn_res["machine_identifier"])
                print(f"✅ Connected to '{conn_res['server_name']}'!")

    # Step 2: Music Library Section
    print_section("STEP 2: MUSIC LIBRARY SELECTION")
    sections_res = plex_client.get_music_sections()
    sections = sections_res.get("sections", [])
    if sections:
        print("Available Music Libraries:")
        for idx, sec in enumerate(sections, 1):
            print(f"  {idx}) {sec['title']} (Section ID: {sec['id']})")
        sec_choice = prompt_input(f"Select Music Library [1-{len(sections)}, default 1]", "1")
        try:
            chosen = sections[int(sec_choice) - 1]
            config.set_env_variable("PLEX_MUSIC_SECTION_ID", chosen["id"])
            config.PLEX_MUSIC_SECTION_ID = chosen["id"]
            print(f"✅ Selected Music Library: '{chosen['title']}' (ID: {chosen['id']})")
        except Exception:
            config.set_env_variable("PLEX_MUSIC_SECTION_ID", sections[0]["id"])
    else:
        sec_id = prompt_input("Enter Music Library Section ID", config.PLEX_MUSIC_SECTION_ID or "1")
        config.set_env_variable("PLEX_MUSIC_SECTION_ID", sec_id)

    # Step 3: AI DJ Brain Configuration
    print_section("STEP 3: AI DJ BRAIN (GOOGLE AI STUDIO / GEMINI)")
    print("Google AI Studio provides a free API key with generous rate limits.")
    print("Get your free key at: https://aistudio.google.com")
    cur_gemini = config.GEMINI_API_KEY
    if cur_gemini:
        masked = cur_gemini[:6] + "..." + cur_gemini[-4:]
        print(f"Current Gemini Key: {masked}")
        update_gemini = prompt_input("Keep this key? (y/n)", "y").lower()
        if update_gemini != "y":
            cur_gemini = None

    if not cur_gemini:
        gemini_key = prompt_input("Enter your Gemini API Key")
        if gemini_key:
            config.set_env_variable("GEMINI_API_KEY", gemini_key)
            config.set_env_variable("AI_MODEL", "gemini-3.5-flash-lite")
            config.GEMINI_API_KEY = gemini_key
            config.AI_MODEL = "gemini-3.5-flash-lite"

    print("\n🔄 Verifying connection to Google AI Studio...")
    ai_test = ai_dj.test_ai_connection()
    if ai_test.get("success"):
        print(f"✅ {ai_test.get('message')}!")
    else:
        print(f"⚠️  AI test warning: {ai_test.get('error')}")

    # Step 4: Guardrails
    print_section("STEP 4: CURATION GUARDRAILS & ROSTER LIMITS")
    ex_live = prompt_input("Exclude live concert tracks from workout playlists? (y/n)", "y").lower() in ("y", "yes")
    ex_holiday = prompt_input("Exclude holiday / Christmas music? (y/n)", "y").lower() in ("y", "yes")
    roster_lim = prompt_input("Maximum [AI] playlists to keep in Plexamp (recycles oldest automatically)", "8")

    config.set_env_variable("EXCLUDE_LIVE", "true" if ex_live else "false")
    config.set_env_variable("EXCLUDE_HOLIDAY", "true" if ex_holiday else "false")
    config.set_env_variable("MAX_AI_PLAYLISTS", roster_lim)

    # Step 4b: Bidirectional Ratings Sync (Plex <-> Navidrome)
    print_section("STEP 4b: BIDIRECTIONAL RATINGS SYNC (PLEX <-> NAVIDROME)")
    print("Automatically keep track user ratings and favorites synchronized between Plex and Navidrome.")
    print("Follows a non-destructive 'fill-missing' policy (existing ratings are never overwritten).")
    cur_ratings_sync = config.get_config("ENABLE_RATINGS_SYNC", "true").lower() in ("true", "1", "yes")
    ratings_sync_choice = prompt_input(
        "Enable bidirectional ratings sync between Plex and Navidrome? (y/n)",
        "y" if cur_ratings_sync else "n",
    ).lower() in ("y", "yes")
    config.set_env_variable("ENABLE_RATINGS_SYNC", "true" if ratings_sync_choice else "false")
    if ratings_sync_choice:
        print("✅ Bidirectional ratings sync enabled.")
    else:
        print("⏸️  Bidirectional ratings sync disabled.")

    # Step 5: Initial Sync
    print_section("STEP 5: INITIAL LIBRARY INGESTION")
    do_sync = prompt_input("Run library sync now to index your music catalog into SQLite? (y/n)", "y").lower() in ("y", "yes")
    if do_sync:
        sync_plex.sync_library()

    print("\n" + "=" * 65)
    print("🎉 SETUP COMPLETE!")
    print("=" * 65)
    print("You can now generate playlists anytime:")
    print("  • Terminal: Run 'python3 create_playlist.py --preset exercise'")
    print("  • macOS Menu Bar: Build and run the native companion app!")
    print("=" * 65 + "\n")

if __name__ == "__main__":
    main()
