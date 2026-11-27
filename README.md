# Lilyco Community YSM Assets

A drop-in, **game-internal hot-loadable** asset source for the Horizon `ysm_models` mod.
Raw YSM models are discovered from AllTheYSM, baked into Horizon's `.bin` mesh +
texture, and published as:

- **GitHub Release** (`assets-latest`): the large `.bin` / `.png` files (practically unlimited space).
- **GitHub Pages**: a tiny `manifest.json` only (a few KB) — Pages artifacts cap at 1 GB, so binaries never touch it.

## Contract

The static site exposes the same endpoints the mod expects:

```
<PAGES_URL>/api/v1/manifest.json      -> {"items":[{slug,title,download_url,texture_url,...}]}
download_url / texture_url            -> https://github.com/<repo>/releases/download/assets-latest/<slug>.bin|.png
```

The mod reads `download_url` / `texture_url` from the manifest rather than
constructing them from the source base, so a static Pages site can point at a Release.

## CI

`.github/workflows/bake.yml` runs on push / manual dispatch / weekly schedule:

1. Read `models/catalog.json` (candidate model ids).
2. For each: `GET https://api.alltheysm.st/v1/model/<id>` — skip models that are not
   `free: true` (paid / license-restricted models are never redistributed).
3. Download `GET /v1/download/<id>/<version>?format=zip` (the ZIP contains a plain
   `ysm.json` + `textures/*.png` — no crypto needed).
4. `scripts/bake_ysm.py` bakes the Bedrock geometry into a 6-group `.bin` mesh
   and copies the texture PNG.
5. Upload all binaries to the `assets-latest` Release with `--clobber`.
6. Generate the manifest, validate it, and publish only that + `index.html` to Pages.

## Local dry run

Put one or more YSM ZIPs in `models/raw/` (named `<slug>.zip`) and run:

```sh
LOCAL=1 python3 scripts/bake_all.py
python3 scripts/validate.py
```

No network, no Release upload — useful for validating the bake pipeline with
models you already have.

## Use in game

```
/ysm_add_source <PAGES_URL>
/ysm_sync
/ysm_hotlist
/ysm_fetch <slug>
/ysm_hot <slug>
/ysm_hot off
```

## Legal

Only models explicitly marked `free: true` by AllTheYSM are baked and published.
Paid / non-public / All Rights Reserved models are skipped regardless of technical
downloadability. Model licenses still belong to their authors; this repo hosts a
technical re-bake for personal use, not a license grant.
