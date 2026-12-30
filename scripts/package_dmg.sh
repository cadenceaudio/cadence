#!/usr/bin/env bash
# Package a self-contained Continuum-<version>-arm64.dmg (with embedded Python) into dist/.
# Usage: scripts/package_dmg.sh [--skip-python-fetch] [--skip-build] [--version X.Y.Z] [--out DIR]
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO_ROOT"

SKIP_PY_FETCH=0
SKIP_BUILD=0
OUT_DIR="$REPO_ROOT/dist"
VERSION_OVERRIDE="${APP_VERSION_OVERRIDE:-}"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --skip-python-fetch) SKIP_PY_FETCH=1; shift ;;
    --skip-build) SKIP_BUILD=1; shift ;;
    --version) VERSION_OVERRIDE="$2"; shift 2 ;;
    --out) OUT_DIR="$2"; shift 2 ;;
    -h|--help)
      echo "Usage: scripts/package_dmg.sh [--skip-python-fetch] [--skip-build] [--version X.Y.Z] [--out DIR]"
      exit 0
      ;;
    *) echo "Unknown option: $1" >&2; exit 2 ;;
  esac
done

VERSION="${VERSION_OVERRIDE:-$(tr -d ' \n\r' < "$REPO_ROOT/VERSION")}"

if [[ "$SKIP_PY_FETCH" -eq 0 && ! -d "$REPO_ROOT/mac_companion/python_runtime/bin" ]]; then
  echo "▶ Fetching pinned embedded Python runtime..."
  "$REPO_ROOT/scripts/fetch_python_runtime.sh"
fi

if [[ "$SKIP_BUILD" -eq 0 ]]; then
  BUILD_ARGS=(--public --no-bump)
  if [[ -n "${CADENCE_SIGN_IDENTITY:-}" ]]; then
    BUILD_ARGS+=(--release)
  fi
  echo "▶ Building public Continuum.app (${BUILD_ARGS[*]})..."
  APP_VERSION_OVERRIDE="$VERSION" NO_RELAUNCH=1 SKIP_ICLOUD_EXPORT=1 "$REPO_ROOT/mac_companion/build_app.sh" "${BUILD_ARGS[@]}"
fi

APP_PATH="$REPO_ROOT/mac_companion/build/Continuum.app"
[[ -d "$APP_PATH" ]] || { echo "❌ Missing $APP_PATH" >&2; exit 1; }

mkdir -p "$OUT_DIR"
DMG_NAME="Continuum-${VERSION}-arm64.dmg"
DMG_PATH="$OUT_DIR/$DMG_NAME"

STAGE_DIR="$(mktemp -d "${TMPDIR:-/tmp}/cadence_dmg_stage.XXXXXX")"
trap 'rm -rf "$STAGE_DIR"' EXIT

cp -R "$APP_PATH" "$STAGE_DIR/Continuum.app"
codesign --verify --deep --strict "$STAGE_DIR/Continuum.app"
ln -s /Applications "$STAGE_DIR/Applications"

rm -f "$DMG_PATH" "${DMG_PATH}.sha256"
echo "▶ Creating $DMG_PATH..."
hdiutil create -volname "Continuum" -srcfolder "$STAGE_DIR" -ov -format UDZO "$DMG_PATH" >/dev/null

if [[ -n "${CADENCE_SIGN_IDENTITY:-}" && -n "${CADENCE_NOTARY_PROFILE:-}" ]]; then
  echo "▶ Signing & notarizing DMG..."
  "$REPO_ROOT/scripts/sign_and_notarize.sh" \
    --dmg "$DMG_PATH" \
    --identity "$CADENCE_SIGN_IDENTITY" \
    --notary-profile "$CADENCE_NOTARY_PROFILE"
fi

(cd "$OUT_DIR" && shasum -a 256 "$DMG_NAME" > "${DMG_NAME}.sha256")
echo "✅ Built: $DMG_PATH"
cat "${DMG_PATH}.sha256"
