#!/usr/bin/env python3
"""Build the patched telegram_bot custom integration.

Steps:
  1. Find the latest stable Home Assistant release on PyPI (or use --ha-version).
  2. Download that release's wheel and extract homeassistant/components/telegram_bot
     (the wheel already contains the compiled translations/*.json files).
  3. Apply every patch in patches/ (fails loudly if one does not apply).
  4. Merge overlay/translations/*.json into strings.json and translations/*.json.
  5. Update the inline_keyboard examples in services.yaml (cosmetic, non-fatal).
  6. Add "version" to manifest.json and write hacs.json.

Prints KEY=VALUE lines (ha_version, version, tag) for GitHub Actions.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOMAIN = "telegram_bot"
OUT_DIR = ROOT / "custom_components" / DOMAIN
PATCH_DIR = ROOT / "patches"
OVERLAY_DIR = ROOT / "overlay"
STATE_FILE = ROOT / "build-state.json"
WHEEL_PREFIX = f"homeassistant/components/{DOMAIN}/"

NEW_EXAMPLE = (
    "'[[{\"text\": \"Approve\", \"callback_data\": \"/approve\", \"style\": \"success\"},\n"
    "{{indent}}{\"text\": \"Deny\", \"callback_data\": \"/deny\", \"style\": \"danger\"}],\n"
    "{{indent}}[{\"text\": \"Docs\", \"url\": \"https://www.home-assistant.io\"}]]'"
)


def log(msg: str) -> None:
    print(msg, file=sys.stderr)


def fetch_json(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=60) as resp:
        return json.load(resp)


def latest_ha_version() -> str:
    return fetch_json("https://pypi.org/pypi/homeassistant/json")["info"]["version"]


def download_component(ha_version: str, dest: Path) -> None:
    data = fetch_json(f"https://pypi.org/pypi/homeassistant/{ha_version}/json")
    wheel = next(
        (u for u in data["urls"] if u["packagetype"] == "bdist_wheel"), None
    )
    if wheel is None:
        raise SystemExit(f"No wheel found on PyPI for homeassistant {ha_version}")
    log(f"Downloading {wheel['filename']} ...")
    with urllib.request.urlopen(wheel["url"], timeout=300) as resp:
        blob = resp.read()
    if hashlib.sha256(blob).hexdigest() != wheel["digests"]["sha256"]:
        raise SystemExit("Wheel checksum mismatch")
    with zipfile.ZipFile(io.BytesIO(blob)) as zf:
        names = [n for n in zf.namelist() if n.startswith(WHEEL_PREFIX)]
        if not names:
            raise SystemExit(f"{WHEEL_PREFIX} not found in wheel")
        for name in names:
            if name.endswith("/") or "__pycache__" in name:
                continue
            target = dest / name[len(WHEEL_PREFIX):]
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(zf.read(name))


def patches_hash() -> str:
    """Hash of everything we add, so a change in our patches triggers a new release."""
    h = hashlib.sha256()
    for path in sorted([*PATCH_DIR.rglob("*"), *OVERLAY_DIR.rglob("*"), Path(__file__)]):
        if path.is_file():
            h.update(path.relative_to(ROOT).as_posix().encode())
            h.update(path.read_bytes())
    return h.hexdigest()[:8]


def apply_patches(component: Path) -> None:
    for patch in sorted(PATCH_DIR.glob("*.patch")):
        log(f"Applying {patch.name}")
        dry = subprocess.run(
            ["patch", "-p1", "--forward", "--dry-run", "--fuzz=2", "-i", str(patch)],
            cwd=component, capture_output=True, text=True,
        )
        if dry.returncode != 0:
            raise SystemExit(
                f"Patch {patch.name} no longer applies to the upstream code:\n"
                f"{dry.stdout}{dry.stderr}"
            )
        subprocess.run(
            ["patch", "-p1", "--forward", "--fuzz=2", "--no-backup-if-mismatch",
             "-i", str(patch)],
            cwd=component, check=True, capture_output=True,
        )


def deep_merge(base: dict, extra: dict) -> dict:
    for key, value in extra.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            deep_merge(base[key], value)
        else:
            base[key] = value
    return base


def write_json(path: Path, data: dict, compact: bool = False) -> None:
    text = json.dumps(data, indent=2, ensure_ascii=False)
    path.write_text(text + "\n", encoding="utf-8")


def merge_translations(component: Path) -> None:
    trans_dir = component / "translations"
    en_overlay = json.loads((OVERLAY_DIR / "translations" / "en.json").read_text("utf-8"))

    strings = component / "strings.json"
    if strings.exists():
        write_json(strings, deep_merge(json.loads(strings.read_text("utf-8")), en_overlay))

    if not (trans_dir / "en.json").exists():
        raise SystemExit("translations/en.json missing from upstream wheel")

    for overlay in sorted((OVERLAY_DIR / "translations").glob("*.json")):
        target = trans_dir / overlay.name
        base = json.loads(target.read_text("utf-8")) if target.exists() else {}
        write_json(target, deep_merge(base, json.loads(overlay.read_text("utf-8"))))
        log(f"Merged translations/{overlay.name}")


def update_services_examples(component: Path) -> None:
    path = component / "services.yaml"
    text = path.read_text("utf-8")
    pattern = re.compile(
        r"(?P<head>\n(?P<ind>[ ]+)inline_keyboard:\n(?:(?P=ind)[ ]+required: true\n)?"
        r"(?P=ind)[ ]+example:\n)(?P<vind>[ ]+)'(?:[^']|'')*'"
    )

    def repl(m: re.Match) -> str:
        ind = m.group("vind")
        return m.group("head") + ind + NEW_EXAMPLE.replace("{{indent}}", ind)

    new_text, count = pattern.subn(repl, text)
    if count == 0:
        log("WARNING: inline_keyboard examples not found in services.yaml (skipped)")
    else:
        log(f"Updated {count} inline_keyboard examples in services.yaml")
    path.write_text(new_text, "utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--ha-version", help="Home Assistant version (default: latest on PyPI)")
    parser.add_argument("--source-dir", type=Path,
                        help="Use a local copy of the original component instead of downloading")
    args = parser.parse_args()

    if args.source_dir and not args.ha_version:
        raise SystemExit("--source-dir requires --ha-version")
    ha_version = args.ha_version or latest_ha_version()
    state = {"ha_version": ha_version, "patches_hash": patches_hash(), "revision": 1}
    if STATE_FILE.exists():
        old = json.loads(STATE_FILE.read_text("utf-8"))
        if old.get("ha_version") == ha_version:
            same = old.get("patches_hash") == state["patches_hash"]
            state["revision"] = old["revision"] if same else old["revision"] + 1
    # 2026.11.3, then 2026.11.3.2, 2026.11.3.3 ... when our patches change
    version = ha_version if state["revision"] == 1 else f"{ha_version}.{state['revision']}"
    log(f"Home Assistant {ha_version} -> integration version {version}")

    if OUT_DIR.exists():
        shutil.rmtree(OUT_DIR)
    OUT_DIR.mkdir(parents=True)
    if args.source_dir:
        shutil.copytree(args.source_dir, OUT_DIR, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("__pycache__"))
    else:
        download_component(ha_version, OUT_DIR)

    if "style=style" in (OUT_DIR / "bot.py").read_text("utf-8"):
        log("NOTE: upstream bot.py already seems to support button styles!")

    apply_patches(OUT_DIR)
    merge_translations(OUT_DIR)
    update_services_examples(OUT_DIR)

    manifest_path = OUT_DIR / "manifest.json"
    manifest = json.loads(manifest_path.read_text("utf-8"))
    manifest["version"] = version
    manifest["codeowners"] = ["@tzagim"]
    manifest["issue_tracker"] = "https://github.com/tzagim/ha-telegram-bot-styles/issues"
    write_json(manifest_path, manifest)

    hacs = {
        "name": "Telegram bot (button styles)",
        "homeassistant": ha_version,
        "render_readme": True,
    }
    write_json(ROOT / "hacs.json", hacs)
    write_json(STATE_FILE, state)

    print(f"ha_version={ha_version}")
    print(f"version={version}")
    print(f"tag=v{version}")


if __name__ == "__main__":
    main()
