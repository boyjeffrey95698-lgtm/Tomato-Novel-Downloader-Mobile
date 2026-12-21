#!/usr/bin/env python3
"""Read / bump / sync the wrapper project's own version number.

Project version is independent from the upstream kernel version (TND_VERSION).
- VERSION is the single source of truth (bare semver, e.g. 1.0.0).
- iOS XcodeGen settings are synced from VERSION.
- Android Gradle reads ../VERSION directly at build time.

Usage:
    python3 scripts/apply_version.py          # sync generated project settings
    python3 scripts/apply_version.py --bump   # increment patch, then sync
"""
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
VERSION_FILE = ROOT / "VERSION"
PROJECT_YML = ROOT / "ios" / "project.yml"


def read_version() -> str:
    version = VERSION_FILE.read_text(encoding="utf-8").strip()
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise SystemExit(f"invalid VERSION (expected x.y.z): {version!r}")
    return version


def version_code(version: str) -> int:
    major, minor, patch = (int(part) for part in version.split("."))
    return major * 10000 + minor * 100 + patch


def bump_patch() -> str:
    major, minor, patch = (int(part) for part in read_version().split("."))
    new_version = f"{major}.{minor}.{patch + 1}"
    VERSION_FILE.write_text(new_version + "\n", encoding="utf-8")
    return new_version


def sync_project_yml(version: str) -> None:
    text = PROJECT_YML.read_text(encoding="utf-8")
    text, n1 = re.subn(
        r'(MARKETING_VERSION:\s*")[^"]+(")',
        lambda m: m.group(1) + version + m.group(2),
        text,
    )
    text, n2 = re.subn(
        r'(CURRENT_PROJECT_VERSION:\s*")[^"]+(")',
        lambda m: m.group(1) + str(version_code(version)) + m.group(2),
        text,
    )
    if n1 != 1 or n2 != 1:
        raise SystemExit("failed to locate version fields in ios/project.yml")
    PROJECT_YML.write_text(text, encoding="utf-8")


def main() -> int:
    version = bump_patch() if "--bump" in sys.argv[1:] else read_version()
    sync_project_yml(version)
    print(version)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
