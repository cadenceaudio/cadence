#!/usr/bin/env bash
# scripts/sign_and_notarize.sh — Inside-out Hardened Runtime signing and optional DMG notarization.
set -euo pipefail

APP_PATH=""
DMG_PATH=""
IDENTITY="${CADENCE_SIGN_IDENTITY:-}"
NOTARY_PROFILE="${CADENCE_NOTARY_PROFILE:-}"
ENTITLEMENTS=""
BUNDLE_ID="${CADENCE_BUNDLE_ID:-com.evilkittens.cadence}"
DRY_RUN=0

usage() {
  cat <<EOF
Usage: scripts/sign_and_notarize.sh --app PATH [options]

Options:
  --app PATH              Path to Cadence.app bundle (required unless --help)
  --dmg PATH              Optional DMG path to sign, notarize, and staple
  --identity NAME         Developer ID Application identity (or CADENCE_SIGN_IDENTITY)
  --notary-profile NAME   xcrun notarytool keychain profile (or CADENCE_NOTARY_PROFILE)
  --entitlements PATH     Release entitlements plist (defaults to mac_companion/Cadence.release.entitlements)
  --bundle-id ID          Bundle identifier (default: com.evilkittens.cadence)
  --dry-run               Print signing & notarization plan without invoking codesign/notarytool
  -h, --help              Show this help
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --app) APP_PATH="${2:-}"; shift 2 ;;
    --dmg) DMG_PATH="${2:-}"; shift 2 ;;
    --identity) IDENTITY="${2:-}"; shift 2 ;;
    --notary-profile) NOTARY_PROFILE="${2:-}"; shift 2 ;;
    --entitlements) ENTITLEMENTS="${2:-}"; shift 2 ;;
    --bundle-id) BUNDLE_ID="${2:-}"; shift 2 ;;
    --dry-run) DRY_RUN=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown option: $1" >&2; exit 2 ;;
  esac
done

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
if [[ -z "$ENTITLEMENTS" ]]; then
  ENTITLEMENTS="$REPO_ROOT/mac_companion/Cadence.release.entitlements"
fi

if [[ -z "$APP_PATH" ]]; then
  echo "❌ --app PATH is required." >&2
  exit 2
fi

if [[ "$DRY_RUN" -eq 0 && -z "$IDENTITY" ]]; then
  echo "❌ Developer ID identity required (--identity or CADENCE_SIGN_IDENTITY)." >&2
  exit 1
fi

if [[ ! -f "$ENTITLEMENTS" ]]; then
  echo "❌ Entitlements file not found: $ENTITLEMENTS" >&2
  exit 1
fi

run_cmd() {
  if [[ "$DRY_RUN" -eq 1 ]]; then
    echo "[dry-run] $*"
  else
    "$@"
  fi
}

echo "🔏 Inside-out Hardened Runtime signing plan for: $APP_PATH (bundle_id=$BUNDLE_ID)"

# 1. Sign nested libraries/binaries inside embedded python_runtime & Frameworks
for sub_dir in "$APP_PATH/Contents/Resources/python_runtime" "$APP_PATH/Contents/Frameworks"; do
  if [[ -d "$sub_dir" ]]; then
    while IFS= read -r -d '' bin_file; do
      if file -b "$bin_file" 2>/dev/null | grep -qE "Mach-O"; then
        run_cmd codesign --force --options runtime --timestamp --sign "$IDENTITY" "$bin_file"
      fi
    done < <(find "$sub_dir" -type f \( -name "*.dylib" -o -name "*.so" -o -perm -111 \) -print0)
  fi
done

# 2. Sign main Swift executable
MAIN_EXEC="$APP_PATH/Contents/MacOS/Cadence"
if [[ -f "$MAIN_EXEC" || "$DRY_RUN" -eq 1 ]]; then
  run_cmd codesign --force --options runtime --timestamp \
    --entitlements "$ENTITLEMENTS" \
    --sign "$IDENTITY" "$MAIN_EXEC"
fi

# 3. Sign outer .app bundle
run_cmd codesign --force --options runtime --timestamp \
  --entitlements "$ENTITLEMENTS" \
  -r="designated => identifier \"$BUNDLE_ID\"" \
  --sign "$IDENTITY" "$APP_PATH"

# 4. Verify signature
run_cmd codesign --verify --deep --strict --verbose=2 "$APP_PATH"

# 5. Optional DMG sign, notarize, staple, and Gatekeeper check
if [[ -n "$DMG_PATH" ]]; then
  run_cmd codesign --force --timestamp --sign "$IDENTITY" "$DMG_PATH"
  if [[ -n "$NOTARY_PROFILE" ]]; then
    run_cmd xcrun notarytool submit "$DMG_PATH" --keychain-profile "$NOTARY_PROFILE" --wait
    run_cmd xcrun stapler staple "$DMG_PATH"
    run_cmd xcrun stapler validate "$DMG_PATH"
    run_cmd spctl -a -vvv -t open --context context:primary-signature "$DMG_PATH"
  else
    echo "ℹ️  CADENCE_NOTARY_PROFILE not set; DMG signed but not submitted to notarytool."
  fi
fi

echo "✅ Release signing pipeline complete."
