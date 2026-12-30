"""Shared helpers for the cli_actions command modules."""
import json


def emit_json(data):
    print(json.dumps(data), flush=True)
