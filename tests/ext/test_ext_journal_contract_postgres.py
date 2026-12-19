import os
import uuid
from collections.abc import Iterator

import pytest

from journal_contract import JournalContract, JournalHarness

psycopg = pytest.importorskip("psycopg")

from tystio.agent.ext.storage.postgres import PostgresEffectJournal, create_schema  # noqa: E402

DSN_VARIABLE = "TYSTIO_TEST_POSTGRES_DSN"
LIVE_DSN = os.environ.get(DSN_VARIABLE, "")
LONG_LEASE_SECONDS = 600.0

pytestmark = pytest.mark.skipif(not LIVE_DSN, reason=f"{DSN_VARIABLE} is not set")


@pytest.fixture
def dsn() -> Iterator[str]:
    schema = f"tystio_{uuid.uuid4().hex[:12]}"
    with psycopg.connect(LIVE_DSN, autocommit=True) as admin:
        admin.execute(f"CREATE SCHEMA {schema}")
    scoped = psycopg.conninfo.make_conninfo(LIVE_DSN, options=f"-csearch_path={schema}")
    create_schema(scoped)
    try:
        yield scoped
    finally:
        with psycopg.connect(LIVE_DSN, autocommit=True) as admin:
            admin.execute(f"DROP SCHEMA {schema} CASCADE")


def _expire_all(dsn: str) -> None:
    with psycopg.connect(dsn, autocommit=True) as connection:
        connection.execute(
            "UPDATE agent_effects SET lease_until = now() - interval '1 second',"
            " dispatch_deadline = CASE WHEN dispatch_deadline IS NULL THEN NULL"
            " ELSE now() - interval '1 second' END"
        )


class TestPostgresEffectJournalContract(JournalContract):
    @pytest.fixture
    def harness(self, dsn: str) -> Iterator[JournalHarness]:
        journal = PostgresEffectJournal(
            dsn, owner_id=f"contract-{uuid.uuid4().hex[:8]}", lease_seconds=LONG_LEASE_SECONDS
        )
        yield JournalHarness(journal, expire=lambda: _expire_all(dsn))
        journal.close()
