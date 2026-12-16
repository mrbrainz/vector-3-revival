"""The script for B14 that tries numbered lines, on the pretend printer."""
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent


def test_damaged_line_is_asked_for_again_and_it_ends_with_heat_off():
    said = subprocess.run([sys.executable, "tools/check_lines.py", "--pretend"], cwd=ROOT,
                          capture_output=True, text=True, timeout=60)
    assert said.returncode == 0, said.stdout + said.stderr
    assert "PASSED" in said.stdout and "Heaters off: yes" in said.stdout
    assert "M104 S1" not in said.stdout and "G28" not in said.stdout
