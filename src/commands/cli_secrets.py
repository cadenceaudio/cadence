"""Secrets on stdin instead of argv (argv is visible to `ps`).

The Mac app replaces the value of a secret flag with "-" and sends {"dest_name": value} as JSON on
stdin together with `--secrets-stdin`; `apply` puts the values back on the parsed args, so every
command handler keeps reading `args.token`, `args.key`, ... unchanged.
"""
import json
import sys

PLACEHOLDER = "-"
# argparse dest names that may arrive on stdin (mirror of SecretArgs.flags in the Swift app).
SECRET_DESTS = frozenset({
    "key", "token", "navidrome_password", "jellyfin_api_key", "lastfm_api_key", "listenbrainz_token", "listenbrainz_backup_token",
    "whoop_client_secret", "whoop_token", "oura_client_secret", "oura_token", "equilibrium_token",
    "vault_passphrase", "vault_unlock", "vault_save", "discover_servers",
})


def register_args(parser):
    parser.add_argument("--secrets-stdin", action="store_true",
                        help="Read secret option values from a JSON object on stdin (flags carry '-' placeholders)")


def apply(args):
    if not getattr(args, "secrets_stdin", False):
        return
    try:
        data = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        data = {}
    for dest, value in (data if isinstance(data, dict) else {}).items():
        if dest in SECRET_DESTS and getattr(args, dest, None) in (PLACEHOLDER, None):
            setattr(args, dest, str(value))
