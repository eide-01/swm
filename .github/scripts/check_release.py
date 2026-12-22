#!/usr/bin/env python3
"""Validate the release tag against the checked-out project version."""

import re
import sys
import tomllib
from pathlib import Path


def check_release(tag: str, project_file: Path = Path("pyproject.toml")) -> str:
    if not re.fullmatch(r"v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)", tag):
        raise ValueError(f"Invalid release tag {tag!r}: expected vMAJOR.MINOR.PATCH")
    with project_file.open("rb") as project:
        version = tomllib.load(project)["project"]["version"]
    if tag != f"v{version}":
        raise ValueError(f"Release tag {tag!r} does not match project version {version!r}")
    return version


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: check_release.py vMAJOR.MINOR.PATCH")
    try:
        print(check_release(sys.argv[1]))
    except (ValueError, KeyError, OSError, tomllib.TOMLDecodeError) as error:
        sys.exit(str(error))
