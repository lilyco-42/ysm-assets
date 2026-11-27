#!/usr/bin/env python3
"""Validate generated artifact BEFORE publishing. Works in LOCAL and CI modes."""
import json
import os
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
BUILD = ROOT / "build" / "release"
m = SITE / "api" / "v1" / "manifest.json"

if not m.exists():
    print("FAIL: manifest.json missing")
    sys.exit(1)

data = json.loads(m.read_text(encoding="utf-8"))
items = data.get("items", [])
print(f"manifest: {len(items)} items, schema={data.get('schema')}, source={data.get('source_name')}")
print(f"manifest size: {m.stat().st_size} B (artifact only carries this + index.html)")

errors = []
for it in items:
    slug = it.get("slug", "")
    for key in ("download_url", "texture_url"):
        url = it.get(key, "")
        if not url.startswith("https://"):
            errors.append(f"{slug}/{key}: invalid url '{url}'")
    # In CI the binaries live in build/release before upload; in local too.
    for ext in (".bin", ".png"):
        p = BUILD / f"{slug}{ext}"
        if not p.exists():
            errors.append(f"{slug}{ext}: local baked file missing")
        elif p.stat().st_size < 100:
            errors.append(f"{slug}{ext}: too small ({p.stat().st_size})")

# Artifact must stay tiny (manifest only); guard against accidentally shipping binaries.
big = [p for p in SITE.rglob("*") if p.is_file() and p.stat().st_size > 1_000_000]
if big:
    errors.append(f"artifact contains large files: {[str(p) for p in big[:5]]}")

if errors:
    print("FAIL:")
    for e in errors:
        print(" -", e)
    sys.exit(1)
print("OK: manifest valid, artifact tiny, all binaries staged for Release")
