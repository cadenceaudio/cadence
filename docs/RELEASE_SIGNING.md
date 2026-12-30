# Continuum Release Signing & Distribution

Continuum uses the bundle identifier `com.evilkittens.cadence` by default (configurable via `CADENCE_BUNDLE_ID`) and automatically migrates existing `UserDefaults` preferences from legacy `com.antigravity.cadence` on first launch.

---

## 1. Current Ad-Hoc Distribution (No Apple Developer Account)

Default builds (`mac_companion/build_app.sh`) use fast ad-hoc signing with `mac_companion/Cadence.entitlements`:

* **Local Network / Same-Mac builds:** Work immediately on Apple Silicon (macOS 13+).
* **Moving to another Mac without Gatekeeper quarantine:**
  ```bash
  rsync -a mac_companion/build/Continuum.app/ othermac:/Applications/Continuum.app/
  ```
* **If downloaded via AirDrop, browser, or iCloud Drive (`Continuum.dmg`):**
  Clear the download quarantine flag once on the destination Mac:
  ```bash
  xattr -dr com.apple.quarantine /Applications/Continuum.app
  ```
  Or right-click **Continuum.app → Open**, or approve in **System Settings → Privacy & Security → Open Anyway**.

---

## 2. Future Developer ID Signing & Notarization

When ready to distribute publicly without Gatekeeper prompts (requires an Apple Developer ID Application certificate and an `xcrun notarytool` keychain profile):

1. Store your App Store Connect / Apple ID notarization credentials once:
   ```bash
   xcrun notarytool store-credentials "cadence-notary" \
     --apple-id "you@example.com" \
     --team-id "YOUR_TEAM_ID" \
     --password "app-specific-password"
   ```
2. Build with inside-out Hardened Runtime signing (`mac_companion/Cadence.release.entitlements`, which disables library validation for embedded `python_runtime` `.dylib`/`.so` modules):
   ```bash
   CADENCE_SIGN_IDENTITY="Developer ID Application: Your Name (TEAMID)" \
   CADENCE_NOTARY_PROFILE="cadence-notary" \
   mac_companion/build_app.sh --release
   ```
3. To sign, notarize, and staple a standalone DMG directly:
   ```bash
   scripts/sign_and_notarize.sh \
     --app mac_companion/build/Continuum.app \
     --dmg /path/to/Continuum.dmg \
     --identity "Developer ID Application: Your Name (TEAMID)" \
     --notary-profile "cadence-notary"
   ```
   Use `--dry-run` to preview the inside-out signing plan without a certificate. Override `CADENCE_BUNDLE_ID` (for example `io.github.cadenceaudio.cadence`) if publishing under a different reverse-DNS identifier.
