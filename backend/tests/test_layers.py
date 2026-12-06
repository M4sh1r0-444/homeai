import subprocess
import sys
from pathlib import Path

import pytest

from scripts.check_layers import check


@pytest.mark.parametrize("path,content", [
    ("api/bad.py", "import app.services.device.gateway"),
    ("api/bad.py", "from ..services import device"),
    ("api/bad.py", "from app.services.device import gateway as hidden"),
    ("services/strategy/bad.py", "from sqlalchemy.orm import Session"),
    ("services/strategy/bad.py", "from ...data.orm.auth import User"),
    ("services/control/bad.py", "from ..strategy import engine"),
    ("services/catalog/bad.py", "from ..control import queue"),
    ("services/device/bad.py", "from app.data.ports.auth import AuthRepository"),
    ("data/bad.py", "from app.services.strategy import engine"),
    ("models/bad.py", "from app.data.orm.auth import User"),
    ("api/bad.py", "from app.core import composition"),
    ("api/bad.py", "import importlib; importlib.import_module('app.services.device')"),
])
def test_rejects_imports(tmp_path, path, content):
    target = tmp_path / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    assert check(tmp_path)
    result = subprocess.run([sys.executable, "scripts/check_layers.py", "--root", str(tmp_path)],
                            capture_output=True, check=False)
    assert result.returncode == 1
    assert b"bad.py:1" in result.stdout


def test_accepts_injection(tmp_path):
    target = tmp_path / "services/strategy/good.py"
    target.parent.mkdir(parents=True)
    target.write_text("from app.data.ports.auth import AuthRepository\n"
                      "class Policy:\n    def __init__(self, repo: AuthRepository): self.repo = repo\n")
    assert check(tmp_path) == []


def test_real_tree():
    assert check(Path("app")) == []
