import base64
import hashlib
import json
import os
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

import config  # noqa: E402
from web import auth, cli, jobs, server, settings, tls  # noqa: E402


class _TmpAppSupport(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        patcher = mock.patch.object(config, "APP_SUPPORT_DIR", self._tmp.name)
        patcher.start()
        self.addCleanup(patcher.stop)


class CertTests(_TmpAppSupport):
    def test_generates_2tier_pki_and_reuses_cert(self):
        cert, key = tls.ensure_cert()
        self.assertEqual(os.stat(key).st_mode & 0o777, 0o600)
        self.assertEqual(os.stat(tls.ca_key_path()).st_mode & 0o777, 0o600)
        self.assertTrue(os.path.exists(tls.ca_path()))
        self.assertTrue(os.path.exists(tls.fullchain_path()))
        first = tls.fingerprint()
        first_ca = tls.ca_fingerprint()
        self.assertRegex(first, r"^([0-9A-F]{2}:){31}[0-9A-F]{2}$")
        self.assertRegex(first_ca, r"^([0-9A-F]{2}:){31}[0-9A-F]{2}$")
        self.assertNotEqual(first, first_ca)
        tls.ensure_cert()
        self.assertEqual(tls.fingerprint(), first)
        self.assertEqual(tls.ca_fingerprint(), first_ca)
        self.assertGreater(tls.expires_at(), 0)

    def test_ca_and_leaf_extensions_and_chain_verify(self):
        with mock.patch.object(settings, "tailscale_info", return_value={"ip": "100.64.1.2", "ipv6": "fd7a:115c:a1e0::2", "dns": "studio.tailnet.ts.net"}):
            settings.save({**settings.DEFAULTS, "public_fqdn": "https://cadence.home.internal:8765/", "host_name": "Studio Mac"})
            tls.ensure_cert()
        openssl = tls._openssl()
        ca_text = tls._cert_text(openssl, tls.ca_path())
        leaf_text = tls._cert_text(openssl, tls.cert_path())
        self.assertIn("CA:TRUE, pathlen:0", ca_text)
        self.assertIn("CA:FALSE", leaf_text)
        self.assertIn("TLS Web Server Authentication", leaf_text)
        ver = subprocess.run([openssl, "verify", "-CAfile", tls.ca_path(), tls.cert_path()], capture_output=True, text=True)
        self.assertEqual(ver.returncode, 0, msg=ver.stderr or ver.stdout)
        sans = tls.cert_sans(openssl)
        for expected in ("DNS:localhost", "IP:127.0.0.1", "IP:::1", "DNS:cadence.home.internal",
                         "DNS:studio-mac", "DNS:studio-mac.local", "DNS:studio.tailnet.ts.net",
                         "IP:100.64.1.2", "IP:fd7a:115c:a1e0::2"):
            self.assertIn(expected, sans)

    def test_cert_is_rsa_and_old_ec_cert_is_replaced(self):
        tls.ensure_cert()
        self.assertTrue(tls._is_rsa(tls._openssl()))
        first = tls.fingerprint()
        with mock.patch.object(tls, "_is_rsa", return_value=False):
            tls.ensure_cert()
        self.assertNotEqual(tls.fingerprint(), first)

    def test_regenerate_replaces_leaf_but_keeps_ca(self):
        tls.ensure_cert()
        first_leaf = tls.fingerprint()
        first_ca = tls.ca_fingerprint()
        tls.ensure_cert(force=True)
        self.assertNotEqual(tls.fingerprint(), first_leaf)
        self.assertEqual(tls.ca_fingerprint(), first_ca)
        self.assertEqual([n for n in os.listdir(tls.tls_dir()) if n.startswith(".tmp_")], [])

    def test_legacy_single_cert_without_ca_upgrades(self):
        tls.ensure_cert()
        old_leaf = tls.fingerprint()
        os.unlink(tls.ca_path())
        os.unlink(tls.ca_key_path())
        os.unlink(tls.fullchain_path())
        tls.ensure_cert()
        self.assertTrue(os.path.exists(tls.ca_path()))
        self.assertTrue(os.path.exists(tls.fullchain_path()))
        self.assertNotEqual(tls.fingerprint(), old_leaf)

    def test_expiring_cert_is_renewed(self):
        tls.ensure_cert()
        first = tls.fingerprint()
        with mock.patch.object(tls, "expires_at", return_value=0):
            tls.ensure_cert()
        self.assertNotEqual(tls.fingerprint(), first)

    def test_cert_covers_local_names(self):
        tls.ensure_cert()
        dns, ips, _ = tls._san_entries()
        self.assertIn("localhost", dns)
        self.assertIn("127.0.0.1", ips)
        self.assertIn("::1", ips)

    def test_missing_openssl_is_a_clear_error(self):
        with mock.patch.object(tls, "_OPENSSL_CANDIDATES", ()), mock.patch("shutil.which", return_value=None):
            with self.assertRaises(tls.TlsError):
                tls.ensure_cert()
            self.assertIn("openssl", tls.status()["error"])

    def test_cert_der_and_status_return_root_ca(self):
        self.assertIsNone(tls.cert_der())
        tls.ensure_cert()
        der = tls.cert_der()
        self.assertIsInstance(der, bytes)
        self.assertGreater(len(der), 0)
        with open(tls.ca_path(), "r", encoding="ascii") as f:
            self.assertEqual(der, ssl.PEM_cert_to_DER_cert(f.read()))
        st = tls.status()
        self.assertEqual(st["cert_path"], tls.cert_path())
        self.assertEqual(st["ca_path"], tls.ca_path())
        self.assertEqual(st["ca_fingerprint"], tls.ca_fingerprint())
        self.assertEqual(base64.b64decode(st["ca_der_b64"]), der)
        self.assertIn("DNS:localhost", st["sans"])

    def test_web_set_identity_change_regenerates_leaf_only(self):
        settings.save({**settings.DEFAULTS, "tls": True, "public_fqdn": "a.home.internal", "host_name": "alpha"})
        tls.ensure_cert()
        ca_fp = tls.ca_fingerprint()
        leaf_1 = tls.fingerprint()
        res = cli.handle(cli._parser().parse_args(["--web-set", json.dumps({"public_fqdn": "b.home.internal"})]))
        self.assertTrue(res["success"])
        self.assertEqual(tls.ca_fingerprint(), ca_fp)
        self.assertNotEqual(tls.fingerprint(), leaf_1)
        leaf_2 = tls.fingerprint()
        res2 = cli.handle(cli._parser().parse_args(["--web-set", json.dumps({"host_name": "beta"})]))
        self.assertTrue(res2["success"])
        self.assertEqual(tls.ca_fingerprint(), ca_fp)
        self.assertNotEqual(tls.fingerprint(), leaf_2)

    def test_url_scheme_follows_setting(self):
        self.assertTrue(settings.connection_addresses()["lan"].startswith("http://"))
        cfg = settings.load()
        cfg["tls"] = True
        settings.save(cfg)
        self.assertTrue(settings.connection_addresses()["lan"].startswith("https://"))
        self.assertTrue(settings.connection_url().startswith("https://"))

    def test_icloud_pointer_mirrors_public_root_ca_only(self):
        with tempfile.TemporaryDirectory() as icloud_tmp, mock.patch.dict(os.environ, {"CADENCE_ICLOUD_DIR": icloud_tmp}):
            settings.save({**settings.DEFAULTS, "tls": True, "icloud_mirror": True})
            tls.ensure_cert()
            settings.write_icloud_pointer()
            remote_dir = settings.icloud_dir()
            per_host_ca = os.path.join(remote_dir, settings.ca_file_name())
            legacy_ca = os.path.join(remote_dir, "cadence-ca.cer")
            self.assertTrue(os.path.exists(per_host_ca))
            self.assertTrue(os.path.exists(legacy_ca))
            expected_der = tls.cert_der()
            with open(per_host_ca, "rb") as f:
                self.assertEqual(f.read(), expected_der)
            with open(legacy_ca, "rb") as f:
                self.assertEqual(f.read(), expected_der)
            with open(os.path.join(remote_dir, "remote.json"), "r", encoding="utf-8") as f:
                remote_obj = json.load(f)
            self.assertEqual(remote_obj["ca_file"], "cadence-ca.cer")
            self.assertEqual(remote_obj["ca_fingerprint"], tls.ca_fingerprint())
            self.assertEqual([n for n in os.listdir(remote_dir) if n.endswith((".key", ".pem"))], [])
            mtime_before = os.stat(legacy_ca).st_mtime_ns
            time.sleep(0.02)
            settings.write_icloud_pointer()
            self.assertEqual(os.stat(legacy_ca).st_mtime_ns, mtime_before)

    def test_icloud_pointer_respects_other_mac_ownership_for_ca(self):
        with tempfile.TemporaryDirectory() as icloud_tmp, mock.patch.dict(os.environ, {"CADENCE_ICLOUD_DIR": icloud_tmp}):
            settings.save({**settings.DEFAULTS, "tls": True, "icloud_mirror": True})
            tls.ensure_cert()
            remote_dir = settings.icloud_dir()
            os.makedirs(remote_dir, exist_ok=True)
            with open(os.path.join(remote_dir, "remote.json"), "w", encoding="utf-8") as f:
                json.dump({"host": "other-mac"}, f)
            with open(os.path.join(remote_dir, "cadence-ca.cer"), "wb") as f:
                f.write(b"other-ca")
            settings.write_icloud_pointer()
            with open(os.path.join(remote_dir, settings.ca_file_name()), "rb") as f:
                self.assertEqual(f.read(), tls.cert_der())
            with open(os.path.join(remote_dir, "cadence-ca.cer"), "rb") as f:
                self.assertEqual(f.read(), b"other-ca")

    def test_icloud_pointer_skips_ca_when_tls_off(self):
        with tempfile.TemporaryDirectory() as icloud_tmp, mock.patch.dict(os.environ, {"CADENCE_ICLOUD_DIR": icloud_tmp}):
            settings.save({**settings.DEFAULTS, "tls": False, "icloud_mirror": True})
            settings.write_icloud_pointer()
            remote_dir = settings.icloud_dir()
            self.assertEqual([n for n in os.listdir(remote_dir) if n.endswith(".cer")], [])


class TlsServerTests(_TmpAppSupport):
    def setUp(self):
        super().setUp()
        cfg = settings.load()
        cfg.update(key="testkey-123", allowed_subnets=["127.0.0.0/8"], icloud_mirror=False, tls=True)
        settings.save(cfg)
        self.httpd = server._Server(("127.0.0.1", 0), server.Handler)
        self.httpd.socket = tls.wrap_server_socket(self.httpd.socket)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.addCleanup(lambda: (self.httpd.shutdown(), self.httpd.server_close()))
        server._throttle = auth.Throttle()

    def client_ctx(self):
        return ssl.create_default_context(cafile=tls.ca_path())

    def test_https_with_root_ca_as_trust_anchor(self):
        req = urllib.request.Request(f"https://127.0.0.1:{self.port}/api/ping", headers={"Authorization": "Bearer testkey-123"})
        with mock.patch.object(jobs, "run_cli", return_value={"success": True}):
            with urllib.request.urlopen(req, context=self.client_ctx(), timeout=10) as r:
                self.assertEqual(r.status, 200)
                self.assertTrue(json.loads(r.read())["success"])

    def test_untrusted_client_is_rejected(self):
        with self.assertRaises(urllib.error.URLError):
            urllib.request.urlopen(f"https://127.0.0.1:{self.port}/", context=ssl.create_default_context(), timeout=10)

    def test_download_cert_serves_root_ca_der(self):
        expected = tls.cert_der()
        for path in ("/download/cert", "/download/cadence-ca.cer", "/download/cadence-remote.cer"):
            with urllib.request.urlopen(f"https://127.0.0.1:{self.port}{path}", context=self.client_ctx(), timeout=10) as r:
                self.assertEqual(r.status, 200)
                self.assertEqual(r.headers.get("Content-Type"), "application/x-x509-ca-cert")
                self.assertIn("cadence-ca.cer", r.headers.get("Content-Disposition", ""))
                self.assertEqual(r.read(), expected)

    def test_hot_reload_serves_new_leaf_without_restart(self):
        ctx = self.client_ctx()
        with ctx.wrap_socket(socket.create_connection(("127.0.0.1", self.port), timeout=5), server_hostname="localhost") as s1:
            fp1 = tls._der_fingerprint(s1.getpeercert(binary_form=True))
        self.assertEqual(fp1, tls.fingerprint())
        time.sleep(0.02)
        tls.ensure_cert(force=True)
        expected_new = tls.fingerprint()
        self.assertNotEqual(expected_new, fp1)
        with ctx.wrap_socket(socket.create_connection(("127.0.0.1", self.port), timeout=5), server_hostname="localhost") as s2:
            fp2 = tls._der_fingerprint(s2.getpeercert(binary_form=True))
        self.assertEqual(fp2, expected_new)

    def test_plain_http_gets_no_answer(self):
        with socket.create_connection(("127.0.0.1", self.port), timeout=5) as s:
            s.sendall(b"GET / HTTP/1.1\r\nHost: x\r\n\r\n")
            try:
                data = s.recv(1024)
            except (ConnectionError, socket.timeout):
                data = b""
        self.assertNotIn(b"HTTP/1.", data[:8])


if __name__ == "__main__":
    unittest.main()
