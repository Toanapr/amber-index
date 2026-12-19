"""Run inside the built importer image with stdin redirected from this file."""

import os
from importlib.util import find_spec
from pathlib import Path

from src.provider_check import DECLARATION, PROMPT, SAMPLE

assert os.geteuid() != 0
assert os.access("data", os.W_OK)
for path in (Path("main.py"), DECLARATION, PROMPT, SAMPLE):
    assert path.read_bytes(), path
    assert not os.access(path, os.W_OK), path

for name in (".env", ".git", "frontend", "src/__pycache__", "src/chat_api.py"):
    assert not Path(name).exists(), name
assert find_spec("fastapi") is None and find_spec("uvicorn") is None
