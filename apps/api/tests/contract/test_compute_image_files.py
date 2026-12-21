# apps/api/tests/contract/test_compute_image_files.py

"""The compute service's image holds exactly the files the worker processes import."""

import ast
import re
from pathlib import Path

API_ROOT = Path(__file__).resolve().parents[2]
DOCKERFILE = API_ROOT.parent / "compute" / "Dockerfile"
WORKER_MODULES = (
    "services/datasets/worker_process.py",
    "services/documents/handlers.py",
    "services/documents/worker_process.py",
)
_COPY_FROM_API = re.compile(r"^COPY --from=api (.+)$", re.MULTILINE)


def test_the_compute_image_copies_every_file_the_workers_import() -> None:
    imported: set[Path] = set()
    for module in WORKER_MODULES:
        _collect(API_ROOT / module, imported)

    assert _copied_python_files() == {str(path.relative_to(API_ROOT)) for path in imported}


def _copied_python_files() -> set[str]:
    dockerfile = DOCKERFILE.read_text(encoding="utf-8").replace("\\\n", " ")
    copies = [match.split() for match in _COPY_FROM_API.findall(dockerfile)]
    return {source for *sources, _ in copies for source in sources if source.endswith(".py")}


def _collect(path: Path, found: set[Path]) -> None:
    """Adds a file and every API file it imports, including imports inside functions."""
    if path in found:
        return
    found.add(path)
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"), filename=str(path))):
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            # An imported name can itself be a module.
            names = [node.module, *(f"{node.module}.{alias.name}" for alias in node.names)]
        else:
            continue
        for name in names:
            for file in _module_files(name):
                _collect(file, found)


def _module_files(name: str) -> list[Path]:
    """Returns the module's file and its parents' `__init__.py` files that exist in the API."""
    parts = name.split(".")
    files = [API_ROOT.joinpath(*parts).with_suffix(".py")]
    files += [
        API_ROOT.joinpath(*parts[:length], "__init__.py") for length in range(1, len(parts) + 1)
    ]
    return [file for file in files if file.is_file()]
