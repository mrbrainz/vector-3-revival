"""Keeps every test away from the owner's own settings, such as the measured bed height.

Set before anything is imported, and passed on to programs the tests start.
"""
import atexit
import os
import shutil
import tempfile

os.environ["VECTOR3_SETTINGS"] = tempfile.mkdtemp(prefix="vector3-test-settings-")
atexit.register(shutil.rmtree, os.environ["VECTOR3_SETTINGS"], ignore_errors=True)
