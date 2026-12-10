"""Every project module an image's entry point imports is in that image (Phase 9). Runs in CI.

Found on 2026-12-10: the API image did not copy src/security/ (added in Phase 9 A1), so the
container could not import its own entry point; Docker runs only behind a gate, so this test
catches it without Docker. Imports are followed through the whole src/ tree, including
imports inside functions (e.g. the factory's lazy imports).
"""

import ast
import fnmatch
import re
from pathlib import Path

import pytest

from tests.conftest import PROJECT_ROOT

IMAGES = {
    "api": ("docker/api/Dockerfile", "src/api/main.py"),
    "assistant": ("docker/assistant/Dockerfile", "src/assistant/app.py"),
}


def module_file(name: str) -> Path | None:
    base = PROJECT_ROOT / Path(*name.split("."))
    for candidate in (base.with_suffix(".py"), base / "__init__.py"):
        if candidate.is_file():
            return candidate
    return None


def project_files(entry: str) -> set[str]:
    """Repo-relative paths of every src/ module reached from `entry`, with package __init__s."""
    todo, seen = [PROJECT_ROOT / entry], set()
    while todo:
        path = todo.pop()
        rel = path.relative_to(PROJECT_ROOT).as_posix()
        if rel in seen:
            continue
        seen.add(rel)
        parts = Path(rel).parts
        for i in range(1, len(parts)):                    # parent packages' __init__.py
            init = PROJECT_ROOT / Path(*parts[:i]) / "__init__.py"
            if init.is_file():
                todo.append(init)
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                names = [node.module] + [f"{node.module}.{a.name}" for a in node.names]
            for name in names:
                if name == "src" or name.startswith("src."):
                    found = module_file(name)
                    if found is not None:
                        todo.append(found)
    return seen


def copied(dockerfile: str) -> list[str]:
    """Sources of every COPY (the last argument is the destination)."""
    out = []
    for line in (PROJECT_ROOT / dockerfile).read_text(encoding="utf-8").splitlines():
        if line.startswith("COPY ") and "--from" not in line:
            out += line.split()[1:-1]
    return out


def allowed(dockerfile: str) -> list[str]:
    ignore = (PROJECT_ROOT / (dockerfile + ".dockerignore")).read_text(encoding="utf-8").splitlines()
    return [line[1:] for line in ignore if line.startswith("!")]


@pytest.mark.parametrize("image", sorted(IMAGES))
def test_image_contains_every_imported_project_module(image):
    dockerfile, entry = IMAGES[image]
    files = project_files(entry)
    sources, allow = copied(dockerfile), allowed(dockerfile)
    not_copied = sorted(f for f in files if not any(f == s or (s.endswith("/") and f.startswith(s)) for s in sources))
    not_allowed = sorted(f for f in files if not any(fnmatch.fnmatch(f, p) for p in allow))
    assert not not_copied, f"{image}: modules not copied by {dockerfile}: {not_copied}"
    assert not not_allowed, f"{image}: modules excluded by {dockerfile}.dockerignore: {not_allowed}"


def test_the_check_finds_a_missing_package():
    """Positive control: the API image's imports include src/security/, and a Dockerfile
    without that COPY would be reported."""
    files = project_files(IMAGES["api"][1])
    assert {"src/security/__init__.py", "src/security/keys.py", "src/security/layer.py"} <= files
    sources = [s for s in copied(IMAGES["api"][0]) if not s.startswith("src/security")]
    missing = [f for f in files if not any(f == s or (s.endswith("/") and f.startswith(s)) for s in sources)]
    assert any(f.startswith("src/security/") for f in missing)
    assert re.search(r"src/security", " ".join(copied(IMAGES["api"][0])))


# ---------------------------------------------------------------- the API image's file tree, run without Docker

def image_tree(dockerfile: str, out: Path, skip: str = "") -> Path:
    """Copy exactly the COPY sources of `dockerfile` (no __pycache__) into `out`."""
    import shutil
    for src in copied(dockerfile):
        if src.endswith(".lock") or (skip and src.startswith(skip)):
            continue
        target = out / src
        if (PROJECT_ROOT / src).is_dir():
            shutil.copytree(PROJECT_ROOT / src, target, ignore=shutil.ignore_patterns("__pycache__"))
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(PROJECT_ROOT / src, target)
    return out


def start_without_key_store(tree: Path):
    import os
    import subprocess
    import sys
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "KEY_STORE_PATH")}
    env.update(BUNDLE_DIR=str(tree / "models" / "F"), SNAPSHOT_PATH=str(tree / "none.duckdb"),
               KEY_STORE_PATH=str(tree / "data" / "security" / "api_keys.json"), PYTHONDONTWRITEBYTECODE="1")
    return subprocess.run([sys.executable, "-m", "uvicorn", "src.api.main:create_app_from_env", "--factory",
                           "--host", "127.0.0.1", "--port", "0", "--workers", "1"],
                          cwd=tree, env=env, capture_output=True, text=True, timeout=120)


def test_api_image_tree_refuses_to_start_without_a_key_store(tmp_path):
    """The local twin of the CI step: exit non-zero for the RIGHT reason (the key store),
    with the image's files only; never by an import error."""
    run = start_without_key_store(image_tree(IMAGES["api"][0], tmp_path / "image"))
    output = run.stdout + run.stderr
    assert run.returncode != 0
    assert "key store not found" in output
    assert "ModuleNotFoundError" not in output


def test_control_without_security_package_fails_on_the_import(tmp_path):
    """Positive control: the image tree as it was before the fix crashes on the import, so the
    test above can tell the two failures apart."""
    run = start_without_key_store(image_tree(IMAGES["api"][0], tmp_path / "old", skip="src/security"))
    output = run.stdout + run.stderr
    assert run.returncode != 0 and "ModuleNotFoundError" in output and "key store not found" not in output
