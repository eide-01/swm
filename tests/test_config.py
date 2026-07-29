from pathlib import Path

import pytest

from d11_workspace_manager.config import load_config
from d11_workspace_manager.errors import ConfigurationError


def test_loads_valid_configuration(tmp_path: Path) -> None:
    file = tmp_path / "config.toml"
    file.write_text('[server]\nhost="d11"\nuser="miche"\nroot="/srv/d11"\n[domains]\nallowed=["projects", "lab"]\n[discovery]\nexclude=["lab/scratch"]\n')
    config = load_config(file)
    assert config.allowed_domains == ("projects", "lab")
    assert config.excluded == frozenset({"lab/scratch"})


def test_missing_configuration_fails(tmp_path: Path) -> None:
    with pytest.raises(ConfigurationError, match="non trovato"):
        load_config(tmp_path / "missing.toml")


@pytest.mark.parametrize("content", [
    '[server]\nhost="x"\nuser="u"\nroot="relative"\n[domains]\nallowed=["lab"]\n',
    '[server]\nhost="x"\nuser="u"\nroot="/srv/d11"\n[domains]\nallowed=[]\n',
    '[server]\nhost="x"\nuser="u"\nroot="/srv/d11"\n[domains]\nallowed=["lab/x"]\n',
    '[server]\nhost="x"\nuser="u"\nroot="/srv/d11"\n[domains]\nallowed=["lab"]\n[discovery]\nexclude=["lab/a/b"]\n',
])
def test_invalid_configuration_fails(tmp_path: Path, content: str) -> None:
    file = tmp_path / "config.toml"
    file.write_text(content)
    with pytest.raises(ConfigurationError):
        load_config(file)
