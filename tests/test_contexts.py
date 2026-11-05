import pytest

from d11_workspace_manager.contexts import Context, parse_identifier
from d11_workspace_manager.errors import InvalidContextError


def test_context_has_stable_paths() -> None:
    context = Context.from_identifier("projects/client-a", "/srv/d11", ("projects",))
    assert context.relative_path == "projects/client-a"
    assert context.remote_path == "/srv/d11/projects/client-a"
    assert context.identifier == "projects/client-a"


@pytest.mark.parametrize("identifier", ["/projects/a", "projects/a/b", "projects/..", "projects/.", "projects//a", "projects/a\\b", "projects/a\x00b"])
def test_rejects_malicious_context_identifiers(identifier: str) -> None:
    with pytest.raises(InvalidContextError):
        parse_identifier(identifier, ("projects", "lab"))


def test_rejects_disallowed_domain() -> None:
    with pytest.raises(InvalidContextError, match="non consentito"):
        parse_identifier("infrastructure/nocodb", ("projects",))


@pytest.mark.parametrize(("identifier", "path"), [(".", "/srv"), ("lab", "/srv/lab"), ("lab/demo", "/srv/lab/demo")])
def test_root_domain_and_child(identifier: str, path: str) -> None:
    context = Context.from_identifier(identifier, "/srv", ("lab",))
    assert context.identifier == identifier
    assert context.remote_path == path
