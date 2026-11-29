"""Shared fixtures. Importing app.py initialises and seeds a database, so point
that at a throwaway file before anything imports it: tests never touch dnd.db."""

import os
import sqlite3
import tempfile

import pytest

os.environ["DATABASE_PATH"] = os.path.join(tempfile.mkdtemp(prefix="dnd-tests-"), "import.db")

import database  # noqa: E402  (must follow the DATABASE_PATH override)


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    """A fresh, empty database for this test, used by `get_db` too."""
    path = str(tmp_path / "test.db")
    monkeypatch.setattr(database, "DATABASE", path)
    database.init_db()
    return path


@pytest.fixture
def client(db_path):
    """A Flask test client talking to this test's database."""
    from app import app

    app.testing = True
    with app.test_client() as c:
        yield c


@pytest.fixture
def db(db_path):
    """A direct connection to this test's database, for setting up and checking state."""
    c = sqlite3.connect(db_path)
    c.row_factory = sqlite3.Row
    yield c
    c.close()
