"""A damaged bed height file: the app says so on screen and does not open."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

CODE = """
import sys
from PySide6.QtWidgets import QMessageBox
from vector3 import app
QMessageBox.critical = lambda *words: print(words[-1])
def never(*_, **__): raise AssertionError("the window opened")
app.MainWindow = never
sys.exit(app.main())
"""


@pytest.mark.parametrize("text", ["z_bottom = oops", "z_bottom = 190.0", "", "\x00\x01"])
def test_damaged_height_is_explained_and_nothing_opens(tmp_path, text):
    file = tmp_path / "measured_height.toml"
    file.write_text(text)
    env = {**os.environ, "HOME": str(tmp_path), "VECTOR3_SETTINGS": str(tmp_path),
           "QT_QPA_PLATFORM": "offscreen"}
    ended = subprocess.run([sys.executable, "-c", CODE], env=env, text=True, timeout=30,
                           cwd=Path(__file__).parents[1], capture_output=True)
    assert ended.returncode == 1, ended.stderr
    assert str(file) in ended.stdout and "Delete that file" in ended.stdout
    assert "paper test again" in ended.stdout
    assert file.read_text() == text         # left for the owner to look at
