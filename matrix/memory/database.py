"""Private, transactional SQLite storage for the primary Linux profile."""

import os
import sqlite3
import stat
from contextlib import closing, contextmanager


@contextmanager
def database(path, schema, *, write=False):
    if write:
        path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    try:
        fd = os.open(
            path,
            os.O_RDWR | os.O_NONBLOCK | os.O_NOFOLLOW | (os.O_CREAT if write else 0),
            0o600,
        )
    except FileNotFoundError:
        if write:
            raise
        yield None
        return
    try:
        info = os.fstat(fd)
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_uid != os.getuid()
            or info.st_mode & 0o077
            or info.st_nlink != 1
        ):
            raise OSError("Expected a private database")
    finally:
        os.close(fd)
    with closing(sqlite3.connect(path, timeout=1.5)) as db, db:
        db.execute("PRAGMA secure_delete = ON")
        if write:
            db.execute("BEGIN IMMEDIATE")
            db.execute(schema)
        yield db
