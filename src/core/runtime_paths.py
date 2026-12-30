"""Where the engine runs from: a source checkout (dev) or inside Cadence.app (bundled).

Inside the app bundle the code is read-only and sealed by the code signature, so nothing may be written there:
no bytecode caches and no data/ directory. Legacy data and credential candidates move to Application Support.
"""
import os
import sys

BUNDLE_MARKER = ".app/Contents/Resources"


def is_bundled(project_dir):
    return BUNDLE_MARKER in os.path.abspath(project_dir)


def data_dir(project_dir, app_name=None):
    """Directory used for the legacy `data/` tree. CADENCE_DATA_DIR wins; bundled runs use Application Support.
    Side effect: in a bundle Python stops writing __pycache__ (the sealed app must stay untouched)."""
    prepare(project_dir)
    override = os.environ.get("CADENCE_DATA_DIR")
    if override:
        return override
    if is_bundled(project_dir):
        name = app_name or os.environ.get("CADENCE_APP_NAME", "Cadence")
        return os.path.expanduser(f"~/Library/Application Support/{name}/data")
    return os.path.join(project_dir, "data")


def prepare(project_dir):
    """Called once at import: stop Python writing __pycache__ into a sealed bundle."""
    if is_bundled(project_dir):
        sys.dont_write_bytecode = True
