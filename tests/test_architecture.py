"""The engine must stay pure. This test is the enforcement, not a convention."""
import ast
import pathlib

ENGINE = pathlib.Path(__file__).resolve().parent.parent / "engine"
FORBIDDEN = {"flask", "sqlalchemy", "webapp"}


def _imported_roots(path: pathlib.Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            roots.add(node.module.split(".")[0])
    return roots


def test_engine_imports_no_web_or_orm():
    offenders = {}
    for path in ENGINE.rglob("*.py"):
        bad = _imported_roots(path) & FORBIDDEN
        if bad:
            offenders[str(path.relative_to(ENGINE))] = sorted(bad)
    assert offenders == {}, f"engine/ must stay pure, found: {offenders}"


def test_engine_package_is_importable():
    import engine

    assert engine is not None
