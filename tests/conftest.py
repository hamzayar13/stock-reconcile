from pathlib import Path

import pytest


@pytest.fixture
def write(tmp_path):
    """write("name.csv", "text") -> Path of a file in a temp directory."""

    def _write(name: str, content: str, encoding: str = "utf-8") -> Path:
        path = tmp_path / name
        path.write_bytes(content.encode(encoding))
        return path

    return _write


EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


@pytest.fixture
def examples() -> Path:
    return EXAMPLES
