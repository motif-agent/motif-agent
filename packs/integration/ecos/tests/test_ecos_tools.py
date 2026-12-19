from tystio.packs import ecos


def test_the_pack_declares_its_name_group_and_codes() -> None:
    pack = ecos.pack
    assert (pack.name, pack.group, pack.license, pack.languages, pack.locales) == (
        "ecos",
        "integration",
        "Apache-2.0",
        (),
        (),
    )
    assert pack.declarations.tools == []
