"""Static asset resolution and MIME mapping for the Cadence remote web server."""
import os

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
STATIC = {"/": ("index.html", "text/html; charset=utf-8")}  # retained for backward compatibility; _resolve_static resolves dynamically

_STATIC_MIME = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/json",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".webmanifest": "application/manifest+json",
}


def _resolve_static(path):
    clean = path.split("?")[0].split("#")[0]
    if clean in ("", "/"):
        clean = "/index.html"
    rel = os.path.normpath(clean.lstrip("/"))
    target = os.path.abspath(os.path.join(STATIC_DIR, rel))
    if not (target == STATIC_DIR or target.startswith(STATIC_DIR + os.sep)):
        return None, None
    if os.path.isfile(target):
        ext = os.path.splitext(target)[1].lower()
        ctype = _STATIC_MIME.get(ext, "application/octet-stream")
        return target, ctype
    return None, None
