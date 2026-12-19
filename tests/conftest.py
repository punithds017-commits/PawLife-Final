"""Isolate import-time Flask initialization from the installed PawLife database."""
import os
from tempfile import TemporaryDirectory

_storage = TemporaryDirectory()
os.environ["PAWLIFE_DB"] = os.path.join(_storage.name, "bootstrap.db")
