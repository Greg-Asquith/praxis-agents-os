# apps/compute/tests/conftest.py

"""Puts the worker code on the path, so tests can compare the service with it."""

import os
import sys
from pathlib import Path

os.environ["OPENPYXL_DEFUSEDXML"] = "True"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "api"))

pytest_plugins = ["driver_testing.plugin"]
