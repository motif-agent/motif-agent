import io
import zipfile
from collections.abc import Mapping
from xml.sax.saxutils import quoteattr

RELATIONSHIP = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
STRICT_RELATIONSHIP = "http://purl.oclc.org/ooxml/officeDocument/relationships"
PACKAGE_RELATIONSHIPS = "http://schemas.openxmlformats.org/package/2006/relationships"
CONTENT_TYPES = "http://schemas.openxmlformats.org/package/2006/content-types"

type Link = tuple[str, str, str]


def relationships(*links: Link, external: tuple[Link, ...] = ()) -> str:
    """Links are (id, kind, target); a kind without a slash is put under the transitional URI."""
    rows = [
        f"<Relationship Id={quoteattr(name)} Type={quoteattr(uri(kind))}"
        f" Target={quoteattr(target)}{mode}/>"
        for group, mode in ((links, ""), (external, ' TargetMode="External"'))
        for name, kind, target in group
    ]
    head = f'<?xml version="1.0"?><Relationships xmlns="{PACKAGE_RELATIONSHIPS}">'
    return f"{head}{''.join(rows)}</Relationships>"


def uri(kind: str) -> str:
    return kind if "/" in kind else f"{RELATIONSHIP}/{kind}"


def content_types(overrides: Mapping[str, str]) -> str:
    defaults = (
        '<Default Extension="rels" '
        'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
    )
    rows = "".join(
        f"<Override PartName={quoteattr('/' + name)} ContentType={quoteattr(kind)}/>"
        for name, kind in overrides.items()
    )
    return f'<?xml version="1.0"?><Types xmlns="{CONTENT_TYPES}">{defaults}{rows}</Types>'


def archive(parts: Mapping[str, str | bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as written:
        for name, content in parts.items():
            written.writestr(name, content)
    return buffer.getvalue()


def package(main: str, content_type: str, parts: Mapping[str, str | bytes]) -> bytes:
    """A package whose main part is ``main``; ``parts`` adds or replaces any part."""
    base: dict[str, str | bytes] = {
        "[Content_Types].xml": content_types({main: content_type}),
        "_rels/.rels": relationships(("rId1", "officeDocument", main)),
    }
    return archive(base | dict(parts))
