"""
Cadence Credential Vault Engine (v2.3.0)

Zero-dependency authenticated encryption vault for API credentials and tokens.
Uses PBKDF2-HMAC-SHA256 (100,000 iterations) key derivation, an authenticated SHA-256 CTR stream cipher with
Encrypt-then-MAC (HMAC-SHA256), and native macOS Keychain integration for seamless multi-device iCloud sync.
"""

import base64
import hashlib
import hmac
import json
import logging
import os
import secrets
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from core import runtime_paths, vault_passphrase
from core.vault_io import atomic_write_private, exclusive_lock, is_secret_key  # noqa: F401

logger = logging.getLogger(__name__)

HOME = Path.home()
APP_SUPPORT_DIR = HOME / "Library" / "Application Support" / "Cadence"
DATA_DIR = Path(runtime_paths.data_dir(str(Path(__file__).resolve().parent.parent.parent)))
ICLOUD_DOCS_ROOT = HOME / "Library" / "Mobile Documents" / "com~apple~CloudDocs"
ICLOUD_CADENCE_DIR = ICLOUD_DOCS_ROOT / "Cadence"

KEYCHAIN_SERVICE = "com.cadence.vault"
KEYCHAIN_ACCOUNT = "master_passphrase"
PBKDF2_ITERATIONS = 100_000
VAULT_VERSION = 1

# Vault States
STATE_UNINITIALIZED = "UNINITIALIZED"
STATE_LOCKED = "LOCKED"
STATE_UNLOCKED = "UNLOCKED"


class CryptoError(Exception):
    """Raised when decryption or authentication fails."""


def _derive_keys(passphrase: str, salt: bytes) -> Tuple[bytes, bytes]:
    """
    Derive a 32-byte encryption key and a 32-byte MAC key using PBKDF2-HMAC-SHA256.
    """
    dk = hashlib.pbkdf2_hmac(
        "sha256",
        passphrase.encode("utf-8"),
        salt,
        PBKDF2_ITERATIONS,
        dklen=64,
    )
    return dk[:32], dk[32:]


def _ctr_keystream(enc_key: bytes, nonce: bytes, length: int) -> bytes:
    """
    Generate a pseudorandom keystream using HMAC-SHA256 in Counter (CTR) mode.
    """
    blocks: List[bytes] = []
    blocks_needed = (length + 31) // 32
    for counter in range(blocks_needed):
        counter_bytes = counter.to_bytes(8, byteorder="big")
        block = hmac.new(enc_key, nonce + counter_bytes, hashlib.sha256).digest()
        blocks.append(block)
    return b"".join(blocks)[:length]


def _xor_bytes(data: bytes, stream: bytes) -> bytes:
    """XOR two byte strings of equal length."""
    return bytes(a ^ b for a, b in zip(data, stream))


def encrypt_payload(plaintext_dict: Dict[str, Any], passphrase: str) -> Dict[str, Any]:
    """
    Encrypt a dictionary payload using PBKDF2 + Authenticated CTR Stream Cipher.
    Follows strict Encrypt-then-MAC construction.
    """
    salt = secrets.token_bytes(16)
    nonce = secrets.token_bytes(16)
    enc_key, mac_key = _derive_keys(passphrase, salt)

    plaintext_bytes = json.dumps(plaintext_dict, sort_keys=True).encode("utf-8")
    keystream = _ctr_keystream(enc_key, nonce, len(plaintext_bytes))
    ciphertext = _xor_bytes(plaintext_bytes, keystream)

    # Authenticate version + salt + nonce + ciphertext
    version_bytes = VAULT_VERSION.to_bytes(4, byteorder="big")
    mac_data = version_bytes + salt + nonce + ciphertext
    tag = hmac.new(mac_key, mac_data, hashlib.sha256).digest()

    return {
        "version": VAULT_VERSION,
        "salt": base64.b64encode(salt).decode("ascii"),
        "nonce": base64.b64encode(nonce).decode("ascii"),
        "ciphertext": base64.b64encode(ciphertext).decode("ascii"),
        "tag": base64.b64encode(tag).decode("ascii"),
        "updated_at": int(time.time()),
    }


def decrypt_payload(envelope: Dict[str, Any], passphrase: str) -> Dict[str, Any]:
    """
    Verify HMAC tag in constant time and decrypt the envelope payload.
    Raises CryptoError if tampered, corrupted, or passphrase is wrong.
    """
    try:
        version = int(envelope.get("version", 0))
        if version != VAULT_VERSION:
            raise CryptoError(f"Unsupported vault version: {version}")

        salt = base64.b64decode(envelope["salt"])
        nonce = base64.b64decode(envelope["nonce"])
        ciphertext = base64.b64decode(envelope["ciphertext"])
        expected_tag = base64.b64decode(envelope["tag"])
    except (KeyError, ValueError, TypeError) as exc:
        raise CryptoError(f"Malformed vault envelope: {exc}") from exc

    if len(salt) != 16 or len(nonce) != 16 or len(expected_tag) != 32:
        raise CryptoError("Invalid cryptographic parameter lengths in envelope.")

    enc_key, mac_key = _derive_keys(passphrase, salt)

    version_bytes = version.to_bytes(4, byteorder="big")
    mac_data = version_bytes + salt + nonce + ciphertext
    computed_tag = hmac.new(mac_key, mac_data, hashlib.sha256).digest()

    if not hmac.compare_digest(computed_tag, expected_tag):
        raise CryptoError("Authentication failed: invalid passphrase or tampered vault.")

    keystream = _ctr_keystream(enc_key, nonce, len(ciphertext))
    plaintext_bytes = _xor_bytes(ciphertext, keystream)

    try:
        data = json.loads(plaintext_bytes.decode("utf-8"))
        if not isinstance(data, dict):
            raise CryptoError("Decrypted payload is not a JSON object.")
        return data
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CryptoError(f"Failed to decode decrypted payload: {exc}") from exc


class KeychainManager:
    """Wrapper around macOS /usr/bin/security for local master passphrase storage."""

    SECURITY_BIN = "/usr/bin/security"

    @classmethod
    def is_available(cls) -> bool:
        return os.path.exists(cls.SECURITY_BIN) and os.access(cls.SECURITY_BIN, os.X_OK)

    @classmethod
    def get_passphrase(cls) -> Optional[str]:
        if cls.is_available():
            try:
                res = subprocess.run(
                    [
                        cls.SECURITY_BIN,
                        "find-generic-password",
                        "-s",
                        KEYCHAIN_SERVICE,
                        "-a",
                        KEYCHAIN_ACCOUNT,
                        "-w",
                    ],
                    capture_output=True,
                    text=True,
                    timeout=5,
                    check=False,
                )
                if res.returncode == 0:
                    pw = res.stdout.rstrip("\r\n")
                    if pw:
                        return pw
            except Exception as exc:
                logger.debug("Keychain read failed for service %s: %s", KEYCHAIN_SERVICE, exc)
        return vault_passphrase.get_headless_passphrase()

    @classmethod
    def set_passphrase(cls, passphrase: str) -> bool:
        if not cls.is_available():
            return False
        try:
            res = subprocess.run(
                [
                    cls.SECURITY_BIN,
                    "add-generic-password",
                    "-U",
                    "-s",
                    KEYCHAIN_SERVICE,
                    "-a",
                    KEYCHAIN_ACCOUNT,
                    "-w",
                    passphrase,
                ],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
            return res.returncode == 0
        except Exception as exc:
            logger.debug("Keychain write failed: %s", exc)
            return False

    @classmethod
    def delete_passphrase(cls) -> bool:
        if not cls.is_available():
            return False
        try:
            res = subprocess.run(
                [
                    cls.SECURITY_BIN,
                    "delete-generic-password",
                    "-s",
                    KEYCHAIN_SERVICE,
                    "-a",
                    KEYCHAIN_ACCOUNT,
                ],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
            return res.returncode == 0
        except Exception as exc:
            logger.debug("Keychain delete failed: %s", exc)
            return False


class CredentialVault:
    """
    Manages the lifecycle, encryption, iCloud synchronization, and memory caching
    of Cadence's sensitive credentials.
    """

    def __init__(
        self,
        icloud_dir: Optional[Path] = None,
        data_dir: Optional[Path] = None,
        app_support_dir: Optional[Path] = None,
    ) -> None:
        self.icloud_dir = icloud_dir or ICLOUD_CADENCE_DIR
        self.data_dir = data_dir or DATA_DIR
        self.app_support_dir = app_support_dir or APP_SUPPORT_DIR

        self._credentials: Dict[str, str] = {}
        self._passphrase: Optional[str] = None
        self._unlocked: bool = False

    @property
    def local_vault_path(self) -> Path:
        """Absolute path to the local Application Support encrypted vault mirror."""
        return self.app_support_dir / "state" / "vault.enc"

    def _resolve_vault_path(self) -> Path:
        """
        Resolve the active vault.enc path, which is strictly local to Application Support.
        Migrates any legacy iCloud state/vault.enc to local Application Support on first run.
        """
        local_state_dir = self.app_support_dir / "state"
        local_vault = local_state_dir / "vault.enc"

        # 1. If local vault already exists, use it
        if local_vault.exists() and local_vault.stat().st_size > 0:
            return local_vault

        # 2. Migrate from Cadence iCloud state if present
        icloud_state_dir = self.icloud_dir / "state"
        icloud_vault = icloud_state_dir / "vault.enc"
        icloud_stub = icloud_state_dir / ".vault.enc.icloud"

        if icloud_stub.exists() and not icloud_vault.exists():
            self._trigger_icloud_download(icloud_stub, icloud_vault)

        if icloud_vault.exists() and icloud_vault.stat().st_size > 0:
            try:
                local_state_dir.mkdir(parents=True, exist_ok=True)
                shutil.copy2(icloud_vault, local_vault)
                icloud_vault.unlink(missing_ok=True)
                icloud_stub.unlink(missing_ok=True)
                (icloud_state_dir / "vault.enc.bak").unlink(missing_ok=True)
                try:
                    if not any(icloud_state_dir.iterdir()):
                        icloud_state_dir.rmdir()
                except Exception:
                    pass
                return local_vault
            except Exception as exc:
                logger.warning("Failed migrating iCloud vault to local: %s", exc)
                return icloud_vault

        # 3. Fallback: Local App Support directory
        local_state_dir.mkdir(parents=True, exist_ok=True)
        return local_vault

    @staticmethod
    def _trigger_icloud_download(stub_path: Path, target_path: Path) -> None:
        """Evict/download iCloud stub file using macOS /usr/bin/brctl."""
        brctl_bin = "/usr/bin/brctl"
        if not os.path.exists(brctl_bin):
            return
        try:
            subprocess.run(
                [brctl_bin, "download", str(stub_path)],
                capture_output=True,
                timeout=5,
                check=False,
            )
            # Wait briefly for iCloud daemon to materialize the file
            for _ in range(10):
                if target_path.exists():
                    break
                time.sleep(0.15)
        except Exception as exc:
            logger.debug("brctl download failed: %s", exc)

    @property
    def vault_path(self) -> Path:
        return self._resolve_vault_path()

    @property
    def backup_path(self) -> Path:
        vp = self.vault_path
        return vp.with_name("vault.enc.bak")

    def status(self) -> Dict[str, Any]:
        """
        Return the current vault state, active path, configured key names,
        and whether a backup file exists.
        """
        vp = self.vault_path
        has_backup = self.backup_path.exists()

        if not vp.exists():
            self._unlocked = False
            return {
                "state": STATE_UNINITIALIZED,
                "path": str(vp),
                "configured_key_names": [],
                "has_backup": has_backup,
            }

        # If not unlocked in memory yet, attempt automatic unlock via Keychain
        if not self._unlocked:
            kc_pass = KeychainManager.get_passphrase()
            if kc_pass:
                self.unlock(kc_pass, save_to_keychain=False)

        if self._unlocked:
            return {
                "state": STATE_UNLOCKED,
                "path": str(vp),
                "configured_key_names": sorted(
                    [k for k, v in self._credentials.items() if v]
                ),
                "has_backup": has_backup,
            }

        return {
            "state": STATE_LOCKED,
            "path": str(vp),
            "configured_key_names": [],
            "has_backup": has_backup,
        }

    def unlock(
        self, passphrase: str, save_to_keychain: bool = True
    ) -> Tuple[bool, str]:
        """
        Attempt to decrypt `vault.enc` with the provided passphrase.
        If successful, caches credentials in RAM, populates os.environ, and
        optionally saves the passphrase to the local macOS Keychain.
        """
        if not passphrase:
            return False, "Passphrase cannot be empty."

        vp = self.vault_path
        if not vp.exists():
            return False, "Vault file does not exist (UNINITIALIZED)."

        try:
            raw_text = vp.read_text(encoding="utf-8")
            envelope = json.loads(raw_text)
        except Exception as exc:
            return False, f"Corrupted vault file structure: {exc}"

        try:
            decrypted = decrypt_payload(envelope, passphrase)
        except CryptoError as exc:
            self._unlocked = False
            return False, str(exc)

        self._credentials = {
            str(k): str(v) for k, v in decrypted.items() if v is not None
        }
        self._passphrase = passphrase
        self._unlocked = True

        if save_to_keychain:
            KeychainManager.set_passphrase(passphrase)

        self._inject_into_environ()
        return True, "Vault unlocked successfully."

    def save_credentials(
        self,
        credentials: Dict[str, str],
        passphrase: Optional[str] = None,
    ) -> Tuple[bool, str]:
        """
        Merge or save credentials into the encrypted vault.
        Requires a passphrase if initializing a new vault or if the vault is locked.
        Locked with flock; merges onto the on-disk vault so concurrent saves don't clobber.
        """
        try:
            with exclusive_lock(self.vault_path):
                return self._save_credentials_locked(credentials, passphrase)
        except OSError as exc:
            return False, f"Cannot lock vault: {exc}"
    def _save_credentials_locked(
        self,
        credentials: Dict[str, str],
        passphrase: Optional[str] = None,
    ) -> Tuple[bool, str]:
        effective_passphrase = (
            passphrase or self._passphrase or KeychainManager.get_passphrase()
        )
        if not effective_passphrase:
            return (
                False,
                "Master passphrase is required to initialize or update a locked vault.",
            )

        vp = self.vault_path
        existing: Dict[str, str] = {}

        if vp.exists():
            # Merge onto what is on disk now, never the cached copy.
            try:
                envelope = json.loads(vp.read_text(encoding="utf-8"))
                decrypted = decrypt_payload(envelope, effective_passphrase)
            except CryptoError as exc:
                return (
                    False,
                    f"Cannot overwrite existing vault with wrong passphrase: {exc}",
                )
            except Exception as exc:
                return False, f"Corrupted vault file structure: {exc}"
            existing = {str(k): str(v) for k, v in decrypted.items() if v is not None}

        # Merge updates: empty string removes a key, non-empty updates it
        merged = dict(existing)
        if not existing:
            # First initialization: import existing plaintext environment keys if available
            env_candidates = [
                self.app_support_dir / "credentials.env",
                self.app_support_dir / ".env",
                self.data_dir / "creds" / "credentials.env",
                self.data_dir / "creds" / ".env",
                self.data_dir / "credentials.env",
                self.data_dir / ".env",
                self.data_dir.parent / "credentials.env",
                self.data_dir.parent / ".env",
            ]
            for p in reversed(env_candidates):
                if p.exists():
                    try:
                        for line in p.read_text(encoding="utf-8").splitlines():
                            line = line.strip()
                            if not line or line.startswith("#") or "=" not in line:
                                continue
                            k, v = line.split("=", 1)
                            merged[k.strip()] = v.strip().strip("\"'")
                    except Exception:
                        pass

        for k, v in credentials.items():
            key_str = str(k).strip()
            if not key_str:
                continue
            if v is None or str(v).strip() == "":
                merged.pop(key_str, None)
            else:
                merged[key_str] = str(v).strip()

        try:
            envelope = encrypt_payload(merged, effective_passphrase)
            envelope_json = json.dumps(envelope, indent=2)

            # Write encrypted vault locally
            vp.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_private(vp, envelope_json)
        except Exception as exc:
            return False, f"Failed to write encrypted vault: {exc}"

        self._credentials = merged
        self._passphrase = effective_passphrase
        self._unlocked = True

        KeychainManager.set_passphrase(effective_passphrase)
        self._inject_into_environ()
        return True, "Credentials encrypted and saved to vault."

    def reset_vault(self) -> Tuple[bool, str]:
        """
        Back up `vault.enc` to `vault.enc.bak`, remove the active vault,
        clear RAM state, and delete the local macOS Keychain entry.
        """
        vp = self.vault_path
        bak = self.backup_path

        try:
            if vp.exists():
                shutil.copy2(vp, bak)
                os.chmod(bak, 0o600)
                vp.unlink()
        except Exception as exc:
            return False, f"Failed to reset vault file: {exc}"

        KeychainManager.delete_passphrase()
        self._credentials.clear()
        self._passphrase = None
        self._unlocked = False
        return True, "Vault reset complete. Previous vault backed up to vault.enc.bak."

    @staticmethod
    def _secure_delete(file_path: Path) -> bool:
        """Overwrite file with random bytes and zeroes before unlinking."""
        if not file_path.exists() or not file_path.is_file():
            return False
        try:
            length = file_path.stat().st_size
            with open(file_path, "ba+", buffering=0) as f:
                if length > 0:
                    f.seek(0)
                    f.write(secrets.token_bytes(length))
                    f.flush()
                    os.fsync(f.fileno())
                    f.seek(0)
                    f.write(b"\x00" * length)
                    f.flush()
                    os.fsync(f.fileno())
            file_path.unlink()
            return True
        except Exception as exc:
            logger.warning("Secure delete failed for %s: %s", file_path, exc)
            try:
                file_path.unlink()
                return True
            except OSError:
                return False

    def purge_plaintext_credentials(self) -> Dict[str, bool]:
        """Securely shred legacy plaintext credential files across Cadence dirs."""
        candidates = [
            self.app_support_dir / "credentials.env",
            self.app_support_dir / ".env",
            self.data_dir / "creds" / "credentials.env",
            self.data_dir / "creds" / ".env",
            self.data_dir / "credentials.env",
            self.data_dir / ".env",
            self.data_dir.parent / "credentials.env",
            self.data_dir.parent / ".env",
        ]
        results: Dict[str, bool] = {}
        for path in candidates:
            if path.exists():
                results[str(path)] = self._secure_delete(path)
            else:
                results[str(path)] = False
        return results

    def _inject_into_environ(self) -> None:
        """Populate os.environ with decrypted credentials."""
        for k, v in self._credentials.items():
            if v:
                os.environ[k] = v

    def load_into_environ(self) -> bool:
        """
        Attempt to unlock the vault silently using the macOS Keychain and
        populate `os.environ`. Safe to call on module import.
        """
        if self._unlocked:
            self._inject_into_environ()
            return True

        vp = self.vault_path
        if not vp.exists():
            return False

        passphrase = KeychainManager.get_passphrase()
        if not passphrase:
            return False

        ok, _ = self.unlock(passphrase, save_to_keychain=False)
        return ok

    def get_credential(self, key: str) -> Optional[str]:
        """
        Retrieve a single credential by key from the unlocked vault,
        falling back to os.environ if not found in vault.
        """
        if not self._unlocked:
            self.load_into_environ()
        if self._unlocked and key in self._credentials:
            return self._credentials[key]
        return os.environ.get(key)


# Singleton instance automatically loaded on import
vault = CredentialVault()
vault.load_into_environ()
