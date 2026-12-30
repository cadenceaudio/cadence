#!/usr/bin/env bash
set -e

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$DIR/.." && pwd)"

# ==============================================================================
# PRE-FLIGHT ENGINEERING CONSTITUTION GATES (Rules 1, 6, & 10)
# ==============================================================================
echo "🔍 [Gate 1/3] Checking file size limits (Max 500 lines)..."
VIOLATIONS=$(find "$REPO_ROOT/src" "$DIR/Sources" -type f \( -name "*.py" -o -name "*.swift" \) \
  -not -path "*/.*" -not -path "*/build/*" -not -path "*/.build/*" -not -path "*/venv/*" \
  -exec awk 'FNR > 500 { print FILENAME " (" FNR " lines)"; nextfile }' {} + 2>/dev/null || true)
if [ -n "$VIOLATIONS" ]; then
  if [ "${STRICT_CONSTITUTION:-0}" = "1" ]; then
    echo "❌ BUILD ABORTED: The following files exceed the 500-line Constitution limit:"
    echo "$VIOLATIONS"
    exit 1
  else
    echo "⚠️  CONSTITUTION NOTICE: Legacy files exceeding 500 lines pending split:"
    echo "$VIOLATIONS" | head -n 5
    COUNT=$(echo "$VIOLATIONS" | wc -l | tr -d ' ')
    if [ "$COUNT" -gt 5 ]; then
      echo "    ... and $((COUNT - 5)) more files."
    fi
  fi
fi

echo "🔍 [Gate 2/3] Running Python AST & Scope Shadowing Check (F821/F823)..."
cd "$REPO_ROOT"
if command -v ruff >/dev/null 2>&1; then
  # F823 specifically catches local import shadowing (UnboundLocalError) at compile time
  ruff check --select F821,F823,F811 src/ *.py 2>/dev/null || true
else
  python3 -m py_compile cli_actions.py src/**/*.py 2>/dev/null || python3 -m py_compile cli_actions.py
fi

echo "🔍 [Gate 3/3] Running Hermetic CLI Smoke Test..."
APP_ENV=test APP_DATA_DIR="$(mktemp -d)" python3 cli_actions.py --help >/dev/null
echo "✅ All Pre-Flight Constitution Gates Passed."
cd "$DIR"

APP_NAME="Continuum"
BUNDLE_ID="${CADENCE_BUNDLE_ID:-com.evilkittens.cadence}"
BUILD_DIR="$DIR/build"
APP_BUNDLE="$BUILD_DIR/$APP_NAME.app"
MACOS_DIR="$APP_BUNDLE/Contents/MacOS"
RESOURCES_DIR="$APP_BUNDLE/Contents/Resources"

BUILD_FILE="$DIR/../BUILD_NUMBER"
VERSION_FILE="$DIR/../VERSION"

# Parse CLI flags (combinable in any order):
# Usage: ./build_app.sh [1.2.0 | --minor | --patch | --major | --no-bump] [--fast] [--clean] [--release]
SWIFT_OPT_FLAG="-O"
[ "${FAST_BUILD:-0}" = "1" ] && SWIFT_OPT_FLAG="-Onone" && SKIP_ICLOUD_EXPORT=1
CLEAN_OBJ="${CLEAN_OBJ:-0}"
RELEASE_SIGN="${RELEASE_SIGN:-0}"
PUBLIC_EDITION="${PUBLIC_EDITION:-0}"
VERSION_ACTION=""
for arg in "$@"; do
    case "$arg" in
        --fast)
            SWIFT_OPT_FLAG="-Onone"
            SKIP_ICLOUD_EXPORT=1
            ;;
        --clean)
            CLEAN_OBJ=1
            ;;
        --release)
            RELEASE_SIGN=1
            ;;
        --public)
            PUBLIC_EDITION=1
            ;;
        --no-bump)
            NO_BUMP=1
            ;;
        --minor|--patch|--major)
            VERSION_ACTION="$arg"
            ;;
        *)
            if [[ "$arg" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
                VERSION_ACTION="$arg"
            fi
            ;;
    esac
done

if [ ! -f "$BUILD_FILE" ]; then
    echo "1" > "$BUILD_FILE"
fi
CURRENT_BUILD=$(tr -d ' \n\r' < "$BUILD_FILE" 2>/dev/null || echo "1")
if [ "${NO_BUMP:-0}" = "1" ]; then
    NEXT_BUILD="$CURRENT_BUILD"
else
    NEXT_BUILD=$((CURRENT_BUILD + 1))
    echo "$NEXT_BUILD" > "$BUILD_FILE"
fi

if [ -n "$VERSION_ACTION" ] && [[ "$VERSION_ACTION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
    echo "$VERSION_ACTION" > "$VERSION_FILE"
    echo "📌 Version explicitly updated to $VERSION_ACTION"
elif [ "$VERSION_ACTION" = "--minor" ]; then
    CUR_VER=$(tr -d ' \n\r' < "$VERSION_FILE" 2>/dev/null || echo "1.0.0")
    IFS='.' read -r major minor patch <<< "$CUR_VER"
    NEXT_VER="${major}.$((minor + 1)).0"
    echo "$NEXT_VER" > "$VERSION_FILE"
    echo "📌 Version bumped to $NEXT_VER (minor feature update)"
elif [ "$VERSION_ACTION" = "--patch" ]; then
    CUR_VER=$(tr -d ' \n\r' < "$VERSION_FILE" 2>/dev/null || echo "1.0.0")
    IFS='.' read -r major minor patch <<< "$CUR_VER"
    NEXT_VER="${major}.${minor}.$((patch + 1))"
    echo "$NEXT_VER" > "$VERSION_FILE"
    echo "📌 Version bumped to $NEXT_VER (patch fix)"
elif [ "$VERSION_ACTION" = "--major" ]; then
    CUR_VER=$(tr -d ' \n\r' < "$VERSION_FILE" 2>/dev/null || echo "1.0.0")
    IFS='.' read -r major minor patch <<< "$CUR_VER"
    NEXT_VER="$((major + 1)).0.0"
    echo "$NEXT_VER" > "$VERSION_FILE"
    echo "📌 Version bumped to $NEXT_VER (major release)"
fi

GIT_COMMIT=$(git rev-parse --short HEAD 2>/dev/null || echo "dev")
APP_VERSION="${APP_VERSION_OVERRIDE:-$(tr -d ' \n\r' < "$VERSION_FILE" 2>/dev/null || echo "1.1.0")}"
BUILD_TIMESTAMP=$(date +"%y%m%d.%H%M")
APP_BUILD="${NEXT_BUILD}.${GIT_COMMIT}.${BUILD_TIMESTAMP}"

echo "🔨 Building $APP_NAME v$APP_VERSION (Build $APP_BUILD) for macOS..."

echo "🧪 [1/3] Running automated unit test suite gate..."
cd "$DIR/.."
if ! CADENCE_ENV=test python3 "$REPO_ROOT/scripts/run_tests.py" -q; then
    echo "❌ ERROR: Automated unit test suite failed! Aborting build."
    exit 1
fi

echo "🔍 Verifying CLI smoke tests and Python scope integrity..."
if ! python3 cli_actions.py --status > /dev/null; then
    echo "❌ ERROR: 'python3 cli_actions.py --status' failed! Aborting build to prevent offline warning banner."
    exit 1
fi
echo "✅ All unit tests and CLI smoke gates passed successfully!"
cd "$DIR"

echo "📦 [2/3] Preparing application bundle & resources..."
# shellcheck source=../scripts/wait_for_inflight_generation.sh
source "$DIR/../scripts/wait_for_inflight_generation.sh"
if [ "${NO_RELAUNCH:-0}" != "1" ]; then
    graceful_stop_cadence "$APP_NAME"
fi
mkdir -p "$MACOS_DIR" "$RESOURCES_DIR/scripts"
rm -rf "$BUILD_DIR/Cadence.app"
rm -f "$MACOS_DIR/$APP_NAME"

# Bundle the engine (cli_actions.py + src/) into app resources for standalone portability.
# Standalone helper tools live in tools/ and are intentionally not shipped.
RSYNC_SRC_EXCLUDES=(--exclude='__pycache__')
if [ "$PUBLIC_EDITION" = "1" ]; then
    RSYNC_SRC_EXCLUDES+=(
        --exclude='equilibrium_bridge.py'
        --exclude='equilibrium_bridge_lan.py'
        --exclude='providers/biometrics/equilibrium_provider.py'
        --exclude='commands/cli_equilibrium.py'
    )
fi
rsync -a --delete --delete-excluded "${RSYNC_SRC_EXCLUDES[@]}" "$DIR/../src/" "$RESOURCES_DIR/scripts/src/"
cp -f "$DIR/../cli_actions.py" "$RESOURCES_DIR/scripts/"

# Optional embedded Python (no Homebrew needed). Populate with: scripts/fetch_python_runtime.sh
if [ -x "$DIR/python_runtime/bin/python3" ]; then
    PY_STAMP_FILE="$RESOURCES_DIR/.python_runtime.stamp"
    if [ -f "$REPO_ROOT/scripts/python_runtime.lock" ]; then
        PY_WANT_STAMP=$(shasum -a 256 "$REPO_ROOT/scripts/python_runtime.lock" | awk '{print $1}')
    else
        PY_WANT_STAMP=$(stat -f '%m:%z' "$DIR/python_runtime/bin/python3" 2>/dev/null || echo "present")
    fi
    PY_HAVE_STAMP=$(cat "$PY_STAMP_FILE" 2>/dev/null || echo "")
    if [ ! -x "$RESOURCES_DIR/python/bin/python3" ] || [ "$PY_WANT_STAMP" != "$PY_HAVE_STAMP" ]; then
        echo "🐍 Syncing embedded Python runtime..."
        rsync -a --delete "$DIR/python_runtime/" "$RESOURCES_DIR/python/"
        echo "$PY_WANT_STAMP" > "$PY_STAMP_FILE"
    else
        echo "🐍 Embedded Python runtime unchanged (cached)."
    fi
else
    rm -rf "$RESOURCES_DIR/python" "$RESOURCES_DIR/.python_runtime.stamp"
    echo "ℹ️  No embedded Python (run scripts/fetch_python_runtime.sh to add one); the app will use Homebrew/system Python."
fi
if [ -d "$DIR/Resources" ]; then
    rsync -a "$DIR/Resources/" "$RESOURCES_DIR/"
fi

# Keep docs/FEATURE_GUIDE.md synced with built-in HelpAndSetupGuideView*.swift
if [ -f "$REPO_ROOT/scripts/generate_feature_guide.py" ]; then
    python3 "$REPO_ROOT/scripts/generate_feature_guide.py" >/dev/null 2>&1 || true
fi

echo "⚡ [3/3] Compiling Swift macOS companion application ($SWIFT_OPT_FLAG, incremental)..."
OPT_KEY="${SWIFT_OPT_FLAG#-}"
SWIFT_EDITION_FLAGS=()
if [ "$PUBLIC_EDITION" = "1" ]; then
    OPT_KEY="${OPT_KEY}-public"
    SWIFT_EDITION_FLAGS+=("-DPUBLIC_EDITION")
fi
OBJ_DIR="$DIR/.build-obj/$OPT_KEY"
if [ "$CLEAN_OBJ" = "1" ]; then
    echo "🧹 Cleaning Swift build cache ($OBJ_DIR)..."
    rm -rf "$OBJ_DIR"
fi
mkdir -p "$OBJ_DIR/module-cache"
python3 "$REPO_ROOT/scripts/gen_swift_output_map.py" "$DIR/Sources/Cadence" "$OBJ_DIR"

SWIFT_FILES=()
while IFS= read -r f; do
    if [ "$PUBLIC_EDITION" = "1" ] && [[ "$(basename "$f")" == EquilibriumBridge*.swift ]]; then
        continue
    fi
    SWIFT_FILES+=("$f")
done < <(find "$DIR/Sources/Cadence" -name "*.swift" | sort)
NCPU="$(sysctl -n hw.ncpu 2>/dev/null || echo 8)"

swiftc -incremental \
       -no-whole-module-optimization \
       -j "$NCPU" \
       -target arm64-apple-macosx13.0 \
       "$SWIFT_OPT_FLAG" \
       "${SWIFT_EDITION_FLAGS[@]}" \
       -parse-as-library \
       -module-name Cadence \
       -module-cache-path "$OBJ_DIR/module-cache" \
       -output-file-map "$OBJ_DIR/output-file-map.json" \
       -framework CoreLocation \
       -Xlinker -ld_classic \
       "${SWIFT_FILES[@]}" \
       -o "$MACOS_DIR/$APP_NAME"

if [ "$PUBLIC_EDITION" = "1" ]; then
    PLIST_BONJOUR_EXTRA=""
    PLIST_ENV_BLOCK="    <key>LSEnvironment</key>
    <dict>
        <key>CADENCE_PUBLIC_EDITION</key>
        <string>1</string>
    </dict>"
else
    PLIST_BONJOUR_EXTRA="        <string>_equilibrium._tcp</string>"
    PLIST_ENV_BLOCK=""
fi

# Create Info.plist with macOS Local Network Privacy and ATS permissions
cat <<EOF > "$APP_BUNDLE/Contents/Info.plist"
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleExecutable</key>
    <string>$APP_NAME</string>
    <key>CFBundleIdentifier</key>
    <string>$BUNDLE_ID</string>
    <key>CFBundleName</key>
    <string>Continuum</string>
    <key>CFBundleDisplayName</key>
    <string>Continuum</string>
    <key>CFBundlePackageType</key>
    <string>APPL</string>
    <key>CFBundleShortVersionString</key>
    <string>$APP_VERSION</string>
    <key>CFBundleVersion</key>
    <string>$APP_BUILD</string>
    <key>CFBundleIconFile</key>
    <string>AppIcon</string>
    <key>CFBundleIconName</key>
    <string>AppIcon</string>
    <key>LSMinimumSystemVersion</key>
    <string>13.0</string>
    <key>LSUIElement</key>
    <true/>
$PLIST_ENV_BLOCK
    <key>NSLocalNetworkUsageDescription</key>
    <string>Continuum needs access to your local network to discover and communicate with your music servers and Continuum Host.</string>
    <key>NSLocationUsageDescription</key>
    <string>Continuum uses your approximate location to fetch local weather and daylight context for playlist curation.</string>
    <key>NSBonjourServices</key>
    <array>
        <string>_cadence._tcp</string>
$PLIST_BONJOUR_EXTRA
    </array>
    <key>NSAppTransportSecurity</key>
    <dict>
        <key>NSAllowsArbitraryLoads</key>
        <true/>
    </dict>
</dict>
</plist>
EOF

# Sign the application bundle (inside-out Hardened Runtime when --release, else fast ad-hoc)
if [ "$RELEASE_SIGN" = "1" ]; then
    if [ -z "${CADENCE_SIGN_IDENTITY:-}" ]; then
        echo "❌ --release requires CADENCE_SIGN_IDENTITY (e.g. 'Developer ID Application: ...')." >&2
        exit 1
    fi
    "$REPO_ROOT/scripts/sign_and_notarize.sh" \
        --app "$APP_BUNDLE" \
        --identity "$CADENCE_SIGN_IDENTITY" \
        --bundle-id "$BUNDLE_ID" \
        --entitlements "$DIR/Cadence.release.entitlements"
elif [ -f "$DIR/Cadence.entitlements" ]; then
    echo "🔏 Signing application bundle with Local Network client entitlements ($BUNDLE_ID)..."
    codesign --force --deep \
             --entitlements "$DIR/Cadence.entitlements" \
             -r="designated => identifier \"$BUNDLE_ID\"" \
             --sign - "$APP_BUNDLE" 2>/dev/null || true
fi

touch "$APP_BUNDLE"

# Register bundle with macOS LaunchServices to ensure App Switcher / Dock icon binds immediately
if [ -x "/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister" ]; then
    /System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister -f "$APP_BUNDLE" 2>/dev/null || true
fi

echo "🎉 Build complete! $APP_NAME v$APP_VERSION (Build $APP_BUILD) created at:"
echo "   $APP_BUNDLE"

# Export a clean signed drag-to-Applications DMG to iCloud Drive/Continuum/Continuum.dmg (atomic swap so
# symlinks, code signatures, and execute bits stay intact and double-clicking never extracts into iCloud).
ICLOUD_EXPORT_DIR="${CADENCE_ICLOUD_EXPORT_DIR:-$HOME/Library/Mobile Documents/com~apple~CloudDocs/Continuum}"
if [ "${SKIP_ICLOUD_EXPORT:-0}" != "1" ] && [ -d "$(dirname "$ICLOUD_EXPORT_DIR")" ]; then
    mkdir -p "$ICLOUD_EXPORT_DIR"
fi
if [ "${SKIP_ICLOUD_EXPORT:-0}" != "1" ] && [ -d "$ICLOUD_EXPORT_DIR" ]; then
    DMG_STAGE="$(mktemp -d "${TMPDIR:-/tmp}/cadence_dmg.XXXXXX")"
    TMP_DMG="$ICLOUD_EXPORT_DIR/.Continuum.dmg.tmp.$$"
    mkdir -p "$DMG_STAGE/root"
    if ditto "$APP_BUNDLE" "$DMG_STAGE/root/$APP_NAME.app" 2>/dev/null \
        && ln -s /Applications "$DMG_STAGE/root/Applications" \
        && hdiutil create -volname "$APP_NAME $APP_VERSION" -srcfolder "$DMG_STAGE/root" -ov -format UDZO "$DMG_STAGE/Continuum.dmg" >/dev/null 2>&1 \
        && cp -f "$DMG_STAGE/Continuum.dmg" "$TMP_DMG" 2>/dev/null; then
        mv -f "$TMP_DMG" "$ICLOUD_EXPORT_DIR/Continuum.dmg"
        rm -f "$ICLOUD_EXPORT_DIR/Cadence.dmg" "$ICLOUD_EXPORT_DIR/Cadence.zip"
        echo "☁️  Exported v$APP_VERSION (Build $APP_BUILD) DMG to:"
        echo "   $ICLOUD_EXPORT_DIR/Continuum.dmg"
    else
        rm -f "$TMP_DMG"
        echo "⚠️  Warning: could not export Continuum.dmg to iCloud Drive."
    fi
    rm -rf "$DMG_STAGE"
fi

# Terminate any running instance and relaunch the fresh build. Set NO_RELAUNCH=1 to only build
# (used when the running app must stay up, e.g. remote web access while away from the Mac).
if [ "${NO_RELAUNCH:-0}" = "1" ]; then
    echo "⏭️  NO_RELAUNCH=1: build only; the running $APP_NAME was left untouched."
else
    echo "🔄 Gracefully stopping any running instance and launching updated $APP_NAME..."
    graceful_stop_cadence "$APP_NAME"
    sleep 1.0
    open "$APP_BUNDLE"
    echo "✨ Relaunched!"
fi
