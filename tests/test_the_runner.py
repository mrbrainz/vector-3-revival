"""tools/test.py names every skipped test: see B97."""
import subprocess
import sys
from pathlib import Path

RUNNER = Path(__file__).resolve().parent.parent / "tools" / "test.py"
TESTS = """import pytest

def test_fine(): pass

@pytest.mark.parametrize("each", ["one - two", "three"])
def test_left_out(each): pytest.skip("not today - or ever")

@pytest.mark.skipif(True, reason="only for a Mac")
def test_elsewhere(): pass
"""


def test_every_skipped_test_is_named_with_its_reason(tmp_path):
    for folder, name, text in (("tools", "test.py", RUNNER.read_text()),
                               ("tests", "test_some.py", TESTS)):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / name).write_text(text)
    run = subprocess.run([sys.executable, tmp_path / "tools" / "test.py"], capture_output=True,
                         text=True, timeout=60)
    assert run.returncode == 0, run.stdout + run.stderr
    listed = run.stdout.partition("SKIPPED:\n")[2].splitlines()
    assert [each.partition("::")[2] for each in listed[:3]] == [
        "test_left_out[one - two]: not today - or ever",
        "test_left_out[three]: not today - or ever", "test_elsewhere: only for a Mac"]
    assert listed[3].startswith("4 tests: 1 passed side by side, 3 skipped, 0 failed")
