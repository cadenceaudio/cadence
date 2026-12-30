"""Tiny stdlib replacement for the parts of `requests` the engine uses (get/post, status_code, json, text, headers).

Keeps the engine standard-library only, which is what lets it run on the embedded Python with no site-packages.
Like requests, HTTP error statuses are returned, not raised; network failures raise OSError subclasses.
"""
import http.client
import json as _json
import ssl
import urllib.error
import urllib.parse
import urllib.request

from core import tls_policy


class Response:
    def __init__(self, status_code, body, headers):
        self.status_code = status_code
        self.content = body
        self.headers = {k.lower(): v for k, v in headers.items()}

    @property
    def ok(self):
        return 200 <= self.status_code < 400

    @property
    def text(self):
        return self.content.decode("utf-8", errors="replace")

    def json(self):
        return _json.loads(self.content.decode("utf-8"))

    def raise_for_status(self):
        if self.status_code >= 400:
            raise urllib.error.HTTPError("", self.status_code, "HTTP error", self.headers, None)


def _flip_scheme(url: str) -> str:
    if url.startswith("https://"):
        return "http://" + url[len("https://"):]
    if url.startswith("http://"):
        return "https://" + url[len("http://"):]
    return url


def _is_scheme_mismatch_error(exc: Exception) -> bool:
    if isinstance(exc, (ssl.SSLError, ConnectionResetError, http.client.RemoteDisconnected)):
        return True
    if isinstance(exc, urllib.error.URLError):
        reason = exc.reason
        if isinstance(reason, (ssl.SSLError, ConnectionResetError, http.client.RemoteDisconnected)):
            return True
        if "WRONG_VERSION_NUMBER" in str(reason).upper():
            return True
    return False


def request(method, url, headers=None, params=None, json=None, timeout=None):
    if params:
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
    data = None
    hdrs = dict(headers or {})
    if json is not None:
        data = _json.dumps(json).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    try:
        with tls_policy.urlopen(req, timeout=timeout, allow_self_signed=True) as resp:
            return Response(resp.status, resp.read(), dict(resp.headers))
    except urllib.error.HTTPError as err:
        return Response(err.code, err.read() or b"", dict(err.headers or {}))
    except Exception as exc:
        host = urllib.parse.urlparse(url).hostname
        if tls_policy.is_local_or_lan_host(host) and _is_scheme_mismatch_error(exc):
            alt_url = _flip_scheme(url)
            if alt_url != url:
                alt_req = urllib.request.Request(alt_url, data=data, headers=hdrs, method=method)
                try:
                    with tls_policy.urlopen(alt_req, timeout=timeout, allow_self_signed=True) as resp:
                        return Response(resp.status, resp.read(), dict(resp.headers))
                except urllib.error.HTTPError as err:
                    return Response(err.code, err.read() or b"", dict(err.headers or {}))
        raise


def get(url, headers=None, params=None, timeout=None):
    return request("GET", url, headers, params, None, timeout)


def post(url, json=None, headers=None, timeout=None):
    return request("POST", url, headers, None, json, timeout)
