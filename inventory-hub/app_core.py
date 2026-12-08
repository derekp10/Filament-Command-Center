"""Owns the Flask application object (L316 modularization, step 1).

Every extracted route module does ``from app_core import app`` and keeps its
``@app.route(...)`` decorators verbatim, so endpoint names, the URL map, and
template/static resolution are unchanged from the pre-carve monolith (this
file lives in the same directory as app.py, so Flask's root_path is
identical). app.py re-exports ``app`` so ``from app import app`` and
``app_module.app`` keep working for every existing test and caller.

Python 3.9 runtime (the container image) — keep syntax 3.9-safe.
"""
from flask import Flask, jsonify  # type: ignore

import config_loader

app = Flask(__name__)


@app.after_request
def add_header(r):
    r.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    return r


@app.errorhandler(config_loader.DevRefusesProdSpoolman)
def dev_refuses_prod_spoolman(e):
    """Group 68's review (A1): dev's FCC whose config names prod's Spoolman refuses every Spoolman
    address (config_loader.get_api_urls raises DevRefusesProdSpoolman), so nothing is sent there. A
    route that doesn't catch the refusal answers it here, as JSON in words (503), where it answered
    an HTML 500 its page couldn't read. The Activity Log has said why already (at most once a
    minute)."""
    return jsonify({"success": False, "error": "dev_refuses_prod_spoolman", "msg": str(e)}), 503
