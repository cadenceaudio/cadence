import Foundation

/// Moves secret option values out of a Python command line (visible to `ps`) onto stdin.
/// Each secret flag keeps a "-" placeholder in argv; the values travel as JSON together with
/// `--secrets-stdin`, and `cli_secrets.apply` restores them before the handlers run.
enum SecretArgs {
    /// argv flag -> argparse dest name (keep in sync with `SECRET_DESTS` in commands/cli_secrets.py).
    static let flags: [String: String] = [
        "--key": "key", "--token": "token", "--navidrome-password": "navidrome_password",
        "--jellyfin-api-key": "jellyfin_api_key", "--lastfm-api-key": "lastfm_api_key",
        "--listenbrainz-token": "listenbrainz_token", "--listenbrainz-backup-token": "listenbrainz_backup_token",
        "--whoop-client-secret": "whoop_client_secret",
        "--whoop-token": "whoop_token", "--oura-client-secret": "oura_client_secret", "--oura-token": "oura_token",
        "--equilibrium-token": "equilibrium_token",
        "--vault-passphrase": "vault_passphrase", "--vault-unlock": "vault_unlock", "--vault-save": "vault_save",
        "--discover-servers": "discover_servers",
    ]

    /// Returns nil when the command line carries no secrets.
    static func split(_ arguments: [String]) -> (arguments: [String], stdin: Data)? {
        var out = arguments
        var secrets: [String: String] = [:]
        var i = 0
        while i < out.count - 1 {
            if let dest = flags[out[i]], out[i + 1] != "-" {
                secrets[dest] = out[i + 1]
                out[i + 1] = "-"
                i += 1
            }
            i += 1
        }
        guard !secrets.isEmpty, let body = try? JSONSerialization.data(withJSONObject: secrets) else { return nil }
        out.append("--secrets-stdin")
        return (out, body)
    }
}
