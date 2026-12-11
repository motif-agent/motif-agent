import importlib
import io
import itertools
import struct
import time
import tracemalloc
import zipfile
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from package_support import archive

PACK = Path(__file__).parents[2].name
shared = importlib.import_module(f"motif.packs.{PACK}._shared.archive")
FUZZ = settings(max_examples=100, derandomize=True, database=None, deadline=None)
TIME_LIMIT_SECONDS = 5
SIMPLE = archive({"a.xml": "<a><b>one</b></a>", "b.xml": "<b>two</b>"})
END = struct.Struct("<4s4H2LH")
CROWD = 20_000
BOUND = 1024 * 1024


def read_all(data: object) -> list[str]:
    with shared.Archive("m", data) as opened:
        return [opened.xml(name).tag for name in sorted(opened.names)]


def test_parts_are_read_as_xml_by_name() -> None:
    assert read_all(SIMPLE) == ["a", "b"]
    assert read_all(bytearray(SIMPLE)) == ["a", "b"]
    assert shared.local("{urn:x}tag") == "tag" and shared.local("tag") == "tag"


def test_namespaced_and_plain_attributes_are_both_kept() -> None:
    data = archive({"a.xml": '<a xmlns:p="urn:p" id="7" p:kind="k"/>'})
    with shared.Archive("m", data) as opened:
        assert opened.xml("a.xml").attrib == {"id": "7", "{urn:p}kind": "k"}


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"", "^m: data: must be non-empty bytes$"),
        ("text", "^m: data: must be non-empty bytes$"),
        (b"%PDF-1.7 not a zip", "^m: data: not a ZIP archive"),
        (b"\0" * (32 * 1024 * 1024 + 1), "^m: data: larger than 33554432 bytes$"),
    ],
)
def test_other_input_is_refused(data: object, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        shared.Archive("m", data)


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("<a><unclosed>", "malformed XML"),
        ("﻿<a/>".encode("utf-16"), "XML must be UTF-8$"),
        ("<!DOCTYPE a>", "DOCTYPE and ENTITY declarations are refused"),
        ('<!DOCTYPE a [<!ENTITY e "x">]><a>&e;</a>', "DOCTYPE and ENTITY declarations"),
        (
            '<?xml version="1.0" encoding="UTF-16"?><!DOCTYPE a><a/>'.encode("utf-16-le"),
            "XML must be UTF-8 without NUL",
        ),
    ],
)
def test_bad_xml_is_refused(content: str | bytes, message: str) -> None:
    with (
        shared.Archive("m", archive({"a.xml": content})) as opened,
        pytest.raises(ValueError, match=f"^m: a.xml: {message}"),
    ):
        opened.xml("a.xml")


def test_an_encoding_declaration_does_not_change_utf8_reading() -> None:
    content = '<?xml version="1.0" encoding="ISO-8859-1"?><a>한글</a>'.encode()
    with shared.Archive("m", archive({"a.xml": content})) as opened:
        assert opened.xml("a.xml").text == "한글"


@pytest.mark.parametrize(
    "declaration",
    [
        '<!DOCTYPE a [<!ENTITY a "aaaaaaaaaa">'
        + "".join(
            f'<!ENTITY {name} "{f"&{before};" * 10}">'
            for before, name in itertools.pairwise("abcd")
        )
        + "]>",
        '<!DOCTYPE a [<!ENTITY x SYSTEM "file:///etc/passwd">]>',
        '<!DOCTYPE a [<!ENTITY % p SYSTEM "http://example.invalid/x.dtd"> %p;]>',
    ],
    ids=["entity-expansion", "external-entity", "parameter-entity"],
)
def test_entity_declarations_are_refused_before_any_expansion(declaration: str) -> None:
    started = time.perf_counter()
    with (
        shared.Archive("m", archive({"a.xml": declaration + "<a>&d;&x;</a>"})) as opened,
        pytest.raises(ValueError, match="DOCTYPE and ENTITY declarations are refused"),
    ):
        opened.xml("a.xml")
    assert time.perf_counter() - started < TIME_LIMIT_SECONDS


def test_parts_and_the_total_are_limited(monkeypatch: pytest.MonkeyPatch) -> None:
    data = archive({"a.xml": f"<a>{'x' * 600}</a>", "b.xml": f"<b>{'y' * 600}</b>"})
    with shared.Archive("m", data) as opened:
        monkeypatch.setattr(shared, "MAX_PART_BYTES", 500)
        with pytest.raises(ValueError, match="^m: a.xml: part is larger than 500 bytes$"):
            opened.read("a.xml")
        monkeypatch.setattr(shared, "MAX_PART_BYTES", 4096)
        monkeypatch.setattr(shared, "MAX_TOTAL_BYTES", 1000)
        opened.reserve(["a.xml", "a.xml"])
        with pytest.raises(ValueError, match="^m: archive: more than 1000 bytes uncompressed$"):
            opened.reserve(["a.xml", "b.xml"])
        opened.xml("a.xml")
        with pytest.raises(ValueError, match="^m: archive: more than 1000 bytes uncompressed$"):
            opened.xml("b.xml")


def test_elements_and_attributes_are_limited_across_parts(monkeypatch: pytest.MonkeyPatch) -> None:
    data = archive({"a.xml": '<a x="1"><b/></a>', "b.xml": '<b y="2" z="3"/>'})
    monkeypatch.setattr(shared, "MAX_ELEMENTS", 2)
    with shared.Archive("m", data) as opened:
        opened.xml("a.xml")
        with pytest.raises(ValueError, match="^m: b.xml: more than 2 XML elements$"):
            opened.xml("b.xml")
    monkeypatch.setattr(shared, "MAX_ELEMENTS", 100)
    monkeypatch.setattr(shared, "MAX_ATTRIBUTES", 2)
    with shared.Archive("m", data) as opened:
        opened.xml("a.xml")
        with pytest.raises(ValueError, match="^m: b.xml: more than 2 '=' signs, the bound on"):
            opened.xml("b.xml")


def test_a_part_of_attributes_is_refused_without_being_parsed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    names = "".join(f' a{index:x}=""' for index in range(shared.MAX_ATTRIBUTES + 1))
    data = archive({"a.xml": f"<a{names}/>"})
    parsed: list[str] = []
    original = shared.Archive._parsed

    def counting(self: object, name: str, content: bytes) -> object:
        parsed.append(name)
        return original(self, name, content)

    monkeypatch.setattr(shared.Archive, "_parsed", counting)
    with (
        shared.Archive("m", data) as opened,
        pytest.raises(ValueError, match="more than 1000000 '=' signs"),
    ):
        opened.xml("a.xml")
    assert parsed == []


def compressed(compress_type: int) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as written:
        written.writestr("a.xml", f"<a>{'x' * 3000}</a>", compress_type=compress_type)
    data = bytearray(buffer.getvalue())
    start = data.index(b"a.xml") + len("a.xml")
    data[start + 10 : start + 30] = bytes(20)
    return bytes(data)


def patched(data: bytes, marker: bytes, offset: int, value: bytes) -> bytes:
    changed = bytearray(data)
    at = changed.index(marker) + offset
    changed[at : at + len(value)] = value
    return bytes(changed)


def shifted_directory(data: bytes) -> bytes:
    at = data.index(b"PK\x05\x06")
    (offset,) = struct.unpack("<I", data[at + 16 : at + 20])
    return patched(data, b"PK\x05\x06", 16, struct.pack("<I", offset + 1000))


def bad_filename() -> bytes:
    buffer = io.BytesIO(SIMPLE)
    with zipfile.ZipFile(buffer, "a") as written:
        written.writestr("x\xff.xml", "a")
    grown = bytearray(buffer.getvalue())
    at = grown.index(b"x\xc3\xbf.xml", grown.index(b"PK\x01\x02"))
    grown[at + 1 : at + 3] = b"\xff\xff"
    return bytes(grown)


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (compressed(zipfile.ZIP_BZIP2), "a.xml: corrupt part"),
        (compressed(zipfile.ZIP_LZMA), "a.xml: corrupt part"),
        (patched(SIMPLE, b"PK\x01\x02", 6, struct.pack("<H", 99)), "data: not a ZIP archive"),
        (shifted_directory(SIMPLE), "corrupt part"),
        (bad_filename(), "data: not a ZIP archive"),
    ],
)
def test_every_archive_error_is_a_prefixed_value_error(data: bytes, message: str) -> None:
    with pytest.raises(ValueError, match=f"^m: .*{message}"):
        read_all(data)


def test_a_part_larger_than_its_header_says_is_cut_off(monkeypatch: pytest.MonkeyPatch) -> None:
    original = zipfile.ZipFile.getinfo

    def lying(self: zipfile.ZipFile, name: str) -> zipfile.ZipInfo:
        info = original(self, name)
        info.file_size = 10
        return info

    monkeypatch.setattr(zipfile.ZipFile, "getinfo", lying)
    with pytest.raises(ValueError, match="^m: a.xml: corrupt part"):
        read_all(archive({"a.xml": f"<a>{'x' * 5000}</a>"}))


def directory(data: bytes) -> tuple[int, int]:
    at = data.rindex(b"PK\x05\x06")
    _, _, _, _, _, size, offset, _ = END.unpack_from(data, at)
    return offset, at


def ended(count: int, size: int, offset: int, comment: bytes = b"") -> bytes:
    return END.pack(b"PK\x05\x06", 0, 0, count, count, size, offset, len(comment)) + comment


def wide(count: int, size: int, offset: int) -> bytes:
    record = struct.pack("<4sQ2H2L4Q", b"PK\x06\x06", 44, 45, 45, 0, 0, count, count, size, offset)
    locator = struct.pack("<4sLQL", b"PK\x06\x07", 0, offset + size, 1)
    return record + locator + ended(0xFFFF, 0xFFFFFFFF, 0xFFFFFFFF)


def crowded(*, declared: int | None = None, zip64: bool = False) -> bytes:
    start, at = directory(SIMPLE)
    entries = SIMPLE[start:at] * CROWD
    count = SIMPLE[start:at].count(b"PK\x01\x02") * CROWD
    if zip64:
        return SIMPLE[:start] + entries + wide(count, len(entries), start)
    shown = min(count, 0xFFFF) if declared is None else declared
    return SIMPLE[:start] + entries + ended(shown, len(entries), start)


def unopened(monkeypatch: pytest.MonkeyPatch) -> list[object]:
    opened: list[object] = []
    original = zipfile.ZipFile

    def opening(file: io.BytesIO) -> zipfile.ZipFile:
        opened.append(file)
        return original(file)

    monkeypatch.setattr(zipfile, "ZipFile", opening)
    return opened


def peak(data: bytes) -> int:
    tracemalloc.start()
    try:
        with pytest.raises(ValueError, match="^m: data: more than 4096 archive entries$"):
            shared.Archive("m", data)
        return tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()


@pytest.mark.parametrize(
    "data",
    [crowded(), crowded(declared=1), crowded(zip64=True)],
    ids=["declared", "understated", "zip64"],
)
def test_a_crowded_directory_is_refused_before_the_archive_is_opened(
    data: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened = unopened(monkeypatch)
    assert peak(data) < BOUND
    assert opened == []


def test_a_declared_entry_count_over_the_limit_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    start, at = directory(SIMPLE)
    opened = unopened(monkeypatch)
    with pytest.raises(ValueError, match="data: more than 4096 archive entries"):
        shared.Archive("m", SIMPLE[:at] + ended(shared.MAX_ENTRIES + 1, at - start, start))
    assert opened == []


def test_ordinary_end_records_are_still_read(monkeypatch: pytest.MonkeyPatch) -> None:
    start, at = directory(SIMPLE)
    commented = SIMPLE[:at] + ended(2, at - start, start, b"PK\x01\x02" * 5000)
    assert read_all(commented) == ["a", "b"]
    assert read_all(SIMPLE[:at] + wide(2, at - start, start)) == ["a", "b"]
    monkeypatch.setattr(shared, "MAX_ENTRIES", 2)
    assert read_all(SIMPLE) == ["a", "b"]


@pytest.mark.parametrize(
    "tail", [b"PK\x05\x06", b"PK\x05\x06" + bytes(10), b"PK\x06\x07" + bytes(16)]
)
def test_a_cut_off_end_record_is_not_a_zip_archive(tail: bytes) -> None:
    for data in (b"x" * 100 + tail, tail):
        with pytest.raises(ValueError, match="^m: data: not a ZIP archive"):
            shared.Archive("m", data)


def test_the_entries_of_the_opened_archive_are_counted_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(shared, "_crowded", lambda data: False)
    monkeypatch.setattr(shared, "MAX_ENTRIES", 1)
    with pytest.raises(ValueError, match="^m: data: more than 1 archive entries$"):
        shared.Archive("m", SIMPLE)


def read_or_refuse(data: bytes) -> None:
    started = time.perf_counter()
    try:
        read_all(data)
    except ValueError:
        pass
    assert time.perf_counter() - started < TIME_LIMIT_SECONDS


@FUZZ
@given(st.binary(min_size=1, max_size=300))
def test_arbitrary_bytes_are_refused_with_a_value_error(data: bytes) -> None:
    read_or_refuse(data)


@FUZZ
@given(st.data())
def test_an_archive_with_damaged_bytes_is_read_or_refused(data: st.DataObject) -> None:
    content = bytearray(SIMPLE)
    for _ in range(data.draw(st.integers(min_value=1, max_value=4), label="edits")):
        at = data.draw(st.integers(min_value=0, max_value=len(content) - 1), label="at")
        content[at] = data.draw(st.integers(min_value=0, max_value=255), label="byte")
    read_or_refuse(bytes(content))


@pytest.mark.parametrize(
    ("value", "message"),
    [
        ("not base64!", "^m: data_base64: not valid base64$"),
        ("−", "^m: data_base64: not valid base64$"),
        ("A" * (shared.MAX_BASE64 + 4), "^m: data_base64: must be base64 text of at most"),
        (b"bytes", "must be base64 text"),
    ],
)
def test_tool_arguments_must_be_base64_within_the_limit(value: object, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        shared.decoded("m", value)
    assert shared.decoded("m", "cGs=") == b"pk"


def test_base64_that_decodes_past_the_limit_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shared, "MAX_BYTES", 2)
    with pytest.raises(ValueError, match="^m: data_base64: larger than 2 bytes once decoded$"):
        shared.decoded("m", "cGtx")


def test_two_entries_with_the_same_name_are_refused() -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as written:
        written.writestr("a.xml", "<a>first</a>")
        with pytest.warns(UserWarning, match="Duplicate name"):
            written.writestr("a.xml", "<a>second</a>")
    with pytest.raises(ValueError, match="^m: data: two archive entries have the same name$"):
        shared.Archive("m", buffer.getvalue())


def test_xml_nested_past_the_depth_bound_is_refused() -> None:
    depth = shared.MAX_DEPTH
    within = archive({"a.xml": "<a>" * depth + "</a>" * depth})
    with shared.Archive("m", within) as opened:
        assert opened.xml("a.xml").tag == "a"
    deeper = archive({"a.xml": "<a>" * (depth + 1) + "</a>" * (depth + 1)})
    with (
        shared.Archive("m", deeper) as opened,
        pytest.raises(ValueError, match=f"^m: a.xml: XML nested deeper than {depth}$"),
    ):
        opened.xml("a.xml")
