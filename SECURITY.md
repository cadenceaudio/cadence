# Security Policy

## Local-First Architecture

Continuum runs locally on your Mac (or your own Docker/LAN host) and does not collect telemetry, analytics, or crash reports.

- **Encrypted Credential Vault:** API keys, server tokens, and passwords are stored in an AES-encrypted local vault (`vault.enc`), never plaintext configuration files.
- **Bring Your Own Keys:** Continuum ships with zero embedded credentials or shared API keys.
- **Local Network & TLS:** Remote Web / Companion features (when enabled) use per-device pairing tokens, optional LAN HTTPS with a local Root CA, and subnet allowlists.

## Not for Public Internet Exposure

Continuum (including the Web Studio, Mobile `#remote`, Native Mac Companion RPC, and Headless Vault Admin) is designed **strictly for trusted private LANs and private VPNs** (such as Tailscale or WireGuard).

- **Do not** port-forward port `8765` on your router or expose Continuum to the public internet.
- **Do not** place Continuum—especially with `CADENCE_HEADLESS_ADMIN=1`—behind an unauthenticated public reverse proxy or public tunnel.
- **No Warranty / No Liability:** Continuum is provided **"as-is"** under the [GNU General Public License v3.0](LICENSE) (Sections 15–16), without warranty or liability of any kind. You are solely responsible for securing your host, network, backups, and credentials.

## Reporting a Vulnerability

Please **do not** open a public GitHub issue for security vulnerabilities.

Instead, report security issues privately using **GitHub Security Advisories** on the `continuumapp/continuum` repository. Include steps to reproduce and any affected component or version.
