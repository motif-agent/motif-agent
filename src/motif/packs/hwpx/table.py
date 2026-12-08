from motif.packs.hwpx import _archive, _body

MODULE = "packs/hwpx/table.py"
type Table = tuple[tuple[str, ...], ...]


def extract(data: bytes) -> tuple[Table, ...]:
    """Tables in order; a merged cell's text is at its top-left and covered cells are empty."""
    return tuple(
        _body.table_grid(table)
        for section in _archive.sections(data)
        for table in _body.tables(section)
    )


__all__ = ["Table", "extract"]
