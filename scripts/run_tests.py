#!/usr/bin/env python3
"""Test the built integration before it is released.

Runs two sets of tests, in a temporary directory:
  1. Home Assistant's own telegram_bot tests, of the version built from, pointed
     at custom_components/telegram_bot instead of the built-in integration.
  2. tests/ of this repo, which cover the button styles.

Needs pytest-homeassistant of the same version and the integration's own
requirements; --requirements prints both, for pip.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from importlib.metadata import version
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COMPONENT = ROOT / "custom_components" / "telegram_bot"
CORE_REPO = "https://github.com/home-assistant/core"
CORE_TESTS = "tests/components/telegram_bot"

PYTEST_INI = """\
[pytest]
asyncio_mode = auto
asyncio_default_fixture_loop_scope = function
# Home Assistant must install its httpx alias before respx is imported
addopts = -p no:respx
pythonpath = .
testpaths = tests
"""


def built_from() -> str:
    """Return the Home Assistant version the integration was built from."""
    state = json.loads((ROOT / "build-state.json").read_text("utf-8"))
    return state["ha_version"]


def requirements(ha_version: str) -> list[str]:
    """Return what has to be installed to run the tests."""
    manifest = json.loads((COMPONENT / "manifest.json").read_text("utf-8"))
    return [f"pytest-homeassistant=={ha_version}", *manifest["requirements"]]


def download_core_tests(ha_version: str, dest: Path) -> Path:
    """Fetch only the telegram_bot tests of that Home Assistant version."""
    subprocess.run(
        ["git", "clone", "--quiet", "--depth=1", f"--branch={ha_version}",
         "--filter=blob:none", "--sparse", "-c", "advice.detachedHead=false",
         CORE_REPO, str(dest)],
        check=True,
    )
    subprocess.run(
        ["git", "-C", str(dest), "sparse-checkout", "set", CORE_TESTS], check=True
    )
    return dest / CORE_TESTS


def redirect_imports(tests: Path) -> None:
    """Point the official tests at the built integration."""
    redirected = 0
    for path in tests.rglob("*.py"):
        text = path.read_text("utf-8")
        redirected += text.count("homeassistant.components.telegram_bot")
        text = text.replace(
            "homeassistant.components.telegram_bot", "custom_components.telegram_bot"
        )
        text = text.replace("from tests.", "from pytest_homeassistant.")
        path.write_text(text, "utf-8")
    if not redirected:
        raise SystemExit("The official tests no longer import telegram_bot as expected")


def main() -> int:
    """Run the tests and return pytest's exit code."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--requirements", action="store_true",
                        help="Only print what to install, one per line")
    args = parser.parse_args()

    ha_version = built_from()
    if args.requirements:
        print("\n".join(requirements(ha_version)))
        return 0
    if (installed := version("homeassistant")) != ha_version:
        raise SystemExit(
            f"Home Assistant {installed} is installed, but the integration was "
            f"built from {ha_version}"
        )

    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / "work"
        # Kept at this path because the tests load their fixtures from it.
        tests = work / CORE_TESTS
        shutil.copytree(download_core_tests(ha_version, Path(tmp) / "core"), tests)
        redirect_imports(tests)
        for path in (ROOT / "tests").glob("test_*.py"):
            shutil.copy(path, tests)
        for package in (work / "tests", work / "tests" / "components"):
            (package / "__init__.py").touch()
        shutil.copytree(COMPONENT, work / "custom_components" / "telegram_bot",
                        ignore=shutil.ignore_patterns("__pycache__"))
        (work / "custom_components" / "__init__.py").touch()
        (work / "pytest.ini").write_text(PYTEST_INI, "utf-8")
        return subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "--disable-warnings"], cwd=work
        ).returncode


if __name__ == "__main__":
    sys.exit(main())
