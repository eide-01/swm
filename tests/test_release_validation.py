import importlib.util
from pathlib import Path

import pytest

pytest.importorskip("tomllib", reason="release validation runs on Python 3.14")

spec = importlib.util.spec_from_file_location(
    "check_release", Path(__file__).resolve().parents[1] / ".github/scripts/check_release.py"
)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def test_release_tag_matches_project_version(tmp_path):
    project = tmp_path / "pyproject.toml"
    project.write_text('[project]\nversion = "0.2.0"\n')
    assert module.check_release("v0.2.0", project) == "0.2.0"


@pytest.mark.parametrize("tag", ["0.2.0", "v0.2", "v00.2.0", "v0.2.0-rc1", "v0.2.1", "v1.0.0\n"])
def test_invalid_or_mismatched_release_tag_is_rejected(tmp_path, tag):
    project = tmp_path / "pyproject.toml"
    project.write_text('[project]\nversion = "0.2.0"\n')
    with pytest.raises(ValueError):
        module.check_release(tag, project)
