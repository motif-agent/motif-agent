"""PDF on pypdf: page text, metadata, form fields, outline, and ``PdfParser`` for documents."""

from tystio.agent.app.pack import Pack
from tystio.packs.pdf import _tools, form, metadata, outline, text
from tystio.packs.pdf.parser import PdfParser

pack = Pack("pdf", group="format", license="Apache-2.0")
pack.tool(name="text.extract", key_scope="call")(_tools.extract_text)
pack.tool(name="metadata.extract", key_scope="call")(_tools.extract_metadata)
pack.tool(name="form.extract", key_scope="call")(_tools.extract_form)
pack.tool(name="outline.extract", key_scope="call")(_tools.extract_outline)

__all__ = ["PdfParser", "form", "metadata", "outline", "pack", "text"]
