import asyncio

from motif.agent._internal.runtime.runs.ids import CountingIds, ids_from, new_id, random_id


def test_identifiers_are_random_hex_by_default() -> None:
    first, second = new_id(), random_id()
    assert len(first) == len(second) == 32
    assert first != second
    int(first, 16)


def test_a_counting_source_makes_repeatable_identifiers_inside_its_block() -> None:
    with ids_from(CountingIds(prefix="op-")):
        assert [new_id(), new_id()] == ["op-0001", "op-0002"]
    assert len(new_id()) == 32


def test_tasks_started_inside_the_block_use_the_same_source() -> None:
    async def made() -> list[str]:
        return list(await asyncio.gather(*(asyncio.to_thread(new_id) for _ in range(3))))

    with ids_from(CountingIds()):
        assert sorted(asyncio.run(made())) == ["id0001", "id0002", "id0003"]
