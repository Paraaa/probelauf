"""Fixtures for the invoicing tests: a real server subprocess and a seeded database."""

import sqlite3
from collections.abc import Iterator

import pytest
from invoicing_helpers import CLOCK, FIXTURES, RunningServer

from invoicing_example import db
from invoicing_example.server import start_in_background


@pytest.fixture(scope="module")
def running_server() -> Iterator[RunningServer]:
    """Start one server per test module. Tests reset its database in place."""
    started = start_in_background()
    try:
        yield RunningServer(url=started.url, db_path=started.db_path)
    finally:
        started.stop()


@pytest.fixture
def server(running_server: RunningServer) -> RunningServer:
    """The running server, reset to :data:`FIXTURES` and :data:`CLOCK`."""
    conn = db.connect(running_server.db_path)
    try:
        db.clear(conn)
        db.seed(conn, FIXTURES)
        db.set_clock(conn, CLOCK)
    finally:
        conn.close()
    return running_server


@pytest.fixture
def conn(server: RunningServer) -> Iterator[sqlite3.Connection]:
    """A direct connection to the seeded server database, for checking state."""
    c = db.connect(server.db_path)
    try:
        yield c
    finally:
        c.close()
