#!/usr/bin/env python3
"""Discover, download, bake and publish a YSM asset source for Horizon.

Large files (.bin/.png) go to a GitHub Release (practically unlimited);
GitHub Pages artifact holds ONLY the tiny manifest, so it never hits the 1 GB cap.

Static API contract (matches ysm_models hot loader):
  <PAGES_URL>/api/v1/manifest.json  -> {items: [{slug,title,download_url,texture_url,...}]}
  download_url / texture_url        -> raw.githubusercontent / release/download URLs
"""
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bake_ysm import bake_zip

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
BUILD = ROOT / "build"
RAW = ROOT / "models" / "raw"
CATALOG = ROOT / "models" / "catalog.json"
REPO = os.environ.get("GITHUB_REPOSITORY", "lilyco-42/ysm-assets").rstrip("/")
PAGES_URL = os.environ.get("PAGES_URL", f"https://{REPO.split('/')[0]}.github.io/{REPO.split('/')[1]}").rstrip("/")
API = os.environ.get("ALLTHEYSM_API", "https://api.alltheysm.st").rstrip("/")
TAG = os.environ.get("RELEASE_TAG", "assets-latest")
MAX_MODELS = int(os.environ.get("MAX_MODELS", "40"))
LOCAL = os.environ.get("LOCAL", "0") == "1" or "--local" in sys.argv
RELEASE_BASE = f"https://github.com/{REPO}/releases/download/{TAG}"


def http_json(url, timeout=25):
    req = urllib.request.Request(url, headers={"User-Agent": "ysm-assets-ci/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def http_download(url, dest, timeout=300, retries=2):
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "ysm-assets-ci/1.0"})
            with urllib.request.urlopen(req, timeout=timeout) as r, open(tmp, "wb") as f:
                while True:
                    chunk = r.read(1 << 18)
                    if not chunk:
                        break
                    f.write(chunk)
            if tmp.stat().st_size < 1000:
                raise ValueError(f"too small: {tmp.stat().st_size}")
            shutil.move(str(tmp), str(dest))
            return dest.stat().st_size
        except Exception as e:
            print(f"  download attempt {attempt + 1} failed: {e}", flush=True)
            if tmp.exists():
                tmp.unlink()
            if attempt < retries:
                time.sleep(2)
    return 0


def gh(*args, check=True):
    env = dict(os.environ)
    env.setdefault("GH_TOKEN", env.get("GITHUB_TOKEN", ""))
    return subprocess.run(["gh", *args], env=env, text=True, capture_output=True, check=check)


def ensure_release():
    r = gh("release", "view", TAG, check=False)
    if r.returncode != 0:
        print(f"creating release {TAG} ...", flush=True)
        gh("release", "create", TAG, "--title", "YSM baked assets",
           "--notes", "Auto-generated baked YSM model binaries and textures. Updated by GH Actions.",
           "--target", os.environ.get("GITHUB_SHA", "main"))
    else:
        print(f"release {TAG} exists", flush=True)


def bake(zip_path, slug):
    work = BUILD / slug
    if work.exists():
        shutil.rmtree(work)
    bake_zip(zip_path, slug, work)
    b = work / "baked_models" / f"{slug}.bin"
    t = work / "assets" / "ysm_models" / "textures" / "entity" / f"{slug}.png"
    if not b.exists() or not t.exists():
        raise RuntimeError("bake produced no output")
    out = BUILD / "release"
    out.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(b, out / f"{slug}.bin")
    shutil.copyfile(t, out / f"{slug}.png")
    return (out / f"{slug}.bin").stat().st_size


def main():
    SITE.mkdir(parents=True, exist_ok=True)
    (SITE / "api" / "v1").mkdir(parents=True, exist_ok=True)
    items = []

    if LOCAL:
        print("== LOCAL mode: bake models/raw/*.zip ==", flush=True)
        for z in sorted(RAW.glob("*.zip")):
            slug = z.stem
            try:
                size = bake(z, slug)
                items.append({
                    "id": f"ysm:{slug}", "slug": slug, "title": slug,
                    "download_url": f"{RELEASE_BASE}/{slug}.bin",
                    "texture_url": f"{RELEASE_BASE}/{slug}.png",
                    "size_bytes": size,
                })
                print(f"  baked {slug} ({size} bytes)", flush=True)
            except Exception as e:
                print(f"  SKIP {slug}: {e}", flush=True)
    else:
        ensure_release()
        catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
        ids = os.environ.get("MODEL_IDS", "").strip()
        targets = [x.strip() for x in ids.split(",") if x.strip()] if ids else [
            c["id"] for c in catalog[:MAX_MODELS]
        ]
        titles = {c["id"]: c.get("title", "") for c in catalog}
        print(f"== REMOTE mode: {len(targets)} candidates ==", flush=True)
        for mid in targets:
            try:
                meta = http_json(f"{API}/v1/model/{mid}")
            except Exception as e:
                print(f"  SKIP {mid} meta: {e}", flush=True)
                continue
            if not meta.get("free"):
                print(f"  SKIP {mid}: not free / license restricted", flush=True)
                continue
            versions = meta.get("versions") or []
            if not versions:
                continue
            ver = versions[-1].get("version") or meta.get("latestVersion")
            zpath = RAW / f"{mid}.zip"
            print(f"  downloading {mid}@{ver} ...", flush=True)
            if not http_download(f"{API}/v1/download/{mid}/{ver}?format=zip", zpath):
                print(f"  SKIP {mid}: download failed", flush=True)
                continue
            try:
                size = bake(zpath, mid)
                items.append({
                    "id": f"ysm:{mid}", "slug": mid,
                    "title": titles.get(mid) or meta.get("displayName", "") or mid,
                    "download_url": f"{RELEASE_BASE}/{mid}.bin",
                    "texture_url": f"{RELEASE_BASE}/{mid}.png",
                    "size_bytes": size,
                })
                print(f"  OK {mid} ({size} bytes)", flush=True)
            except Exception as e:
                print(f"  SKIP {mid} bake: {e}", flush=True)

        # Upload all baked files to the Release in one call (idempotent).
        files = sorted(str(p) for p in (BUILD / "release").glob("*"))
        if files:
            print(f"uploading {len(files)} files to release {TAG} ...", flush=True)
            r = gh("release", "upload", TAG, *files, "--clobber", check=False)
            if r.returncode != 0:
                print("upload stderr:", r.stderr[-1500:], flush=True)

    manifest = {
        "schema": "mc-horizon-asset-manifest/v1",
        "source_name": "Lilyco Community YSM Assets",
        "public_url": PAGES_URL,
        "release_url": f"https://github.com/{REPO}/releases/tag/{TAG}",
        "items": items,
        "total": len(items),
        "total_ysm": len(items),
    }
    (SITE / "api" / "v1" / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )
    (SITE / "index.html").write_text(
        "<!doctype html><meta charset=utf-8><title>YSM Assets</title>"
        f"<h1>Lilyco Community YSM Assets</h1><p>{len(items)} models baked.</p>"
        f"<p>Add source in game: <code>/ysm_add_source {PAGES_URL}</code></p>",
        encoding="utf-8",
    )
    print(f"DONE: {len(items)} models; manifest size={(SITE / 'api' / 'v1' / 'manifest.json').stat().st_size}B", flush=True)
    with open(os.environ.get("GITHUB_OUTPUT", "/dev/null"), "a") as f:
        f.write(f"count={len(items)}\n")
        f.write(f"tag={TAG}\n")


if __name__ == "__main__":
    main()
