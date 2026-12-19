from tystio.packs import kosis


def test_the_pack_declares_its_name_group_and_codes() -> None:
    pack = kosis.pack
    assert (pack.name, pack.group, pack.license, pack.languages, pack.locales) == (
        "kosis",
        "integration",
        "Apache-2.0",
        (),
        (),
    )
    assert pack.declarations.tools == []
