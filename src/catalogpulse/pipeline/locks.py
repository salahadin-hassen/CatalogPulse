"""One active run per source, enforced by PostgreSQL session-level advisory locks.

The lock lives on a dedicated connection for the duration of a run, so it
works across processes (CLI and API) and is released automatically by the
server if the process dies, which is also how stale `running` rows are detected.
"""

from sqlalchemy import Connection, Engine, text

LOCK_NAMESPACE = 0x43505553  # "CPUS"; first key of pg_try_advisory_lock(int4, int4)


class SourceBusy(RuntimeError):
    pass


class SourceRunLock:
    def __init__(self, engine: Engine, source_id: int):
        self._engine = engine
        self.source_id = source_id
        self._conn: Connection | None = None

    def try_acquire(self) -> bool:
        conn = self._engine.connect()
        got = conn.execute(text("SELECT pg_try_advisory_lock(:ns, :sid)"),
                           {"ns": LOCK_NAMESPACE, "sid": self.source_id}).scalar()
        conn.commit()  # session-level lock survives; don't sit idle in a transaction
        if got:
            self._conn = conn
            return True
        conn.close()
        return False

    def acquire_or_raise(self) -> "SourceRunLock":
        if not self.try_acquire():
            raise SourceBusy(f"source {self.source_id} already has an extraction in progress")
        return self

    def release(self) -> None:
        if self._conn is None:
            return
        try:
            self._conn.execute(text("SELECT pg_advisory_unlock(:ns, :sid)"),
                               {"ns": LOCK_NAMESPACE, "sid": self.source_id})
            self._conn.commit()
        finally:
            self._conn.close()
            self._conn = None

    def __enter__(self) -> "SourceRunLock":
        return self.acquire_or_raise()

    def __exit__(self, *exc) -> None:
        self.release()
