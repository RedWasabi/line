"""
Read and write files in the bot's GitHub Gist (same Gist as watchlist.json / fade_monitor.json).
Needs GIST_ID and GH_PAT. A PATCH only touches the files it names, so other bot files are left alone.
"""
import os

import requests

GIST_ID = os.environ.get("GIST_ID", "")
GH_PAT = os.environ.get("GH_PAT", "")


def available():
    return bool(GIST_ID and GH_PAT)


def _headers():
    return {"Authorization": f"token {GH_PAT}", "Accept": "application/vnd.github.v3+json"}


def read(names):
    """{name: content or None if the file is not in the Gist}. Raises if the Gist cannot be read,
    so a caller never overwrites state it could not load. Files over 1 MB come back truncated
    in the API response and are fetched from raw_url."""
    r = requests.get(f"https://api.github.com/gists/{GIST_ID}", headers=_headers(), timeout=30)
    r.raise_for_status()
    files = r.json().get("files", {})
    out = {}
    for n in names:
        f = files.get(n)
        if not f:
            out[n] = None
        elif f.get("truncated"):
            raw = requests.get(f["raw_url"], headers=_headers(), timeout=60)
            raw.raise_for_status()
            out[n] = raw.text
        else:
            out[n] = f.get("content")
    return out


def write(files):
    """files = {name: text}. Raises on failure."""
    r = requests.patch(f"https://api.github.com/gists/{GIST_ID}", headers=_headers(),
                       json={"files": {n: {"content": c} for n, c in files.items()}}, timeout=60)
    r.raise_for_status()
