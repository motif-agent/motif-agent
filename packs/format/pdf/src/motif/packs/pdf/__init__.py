"""PDF on pypdf: page text, metadata, form fields, outline, and ``PdfParser`` for documents."""

from motif.agent.app.pack import Pack
from motif.packs.pdf import _tools, form, metadata, outline, text
from motif.packs.pdf.parser import PdfParser

pack = Pack("pdf", group="format", license="Apache-2.0")
pack.tool(name="text.extract")(_tools.extract_text)
pack.tool(name="metadata.extract")(_tools.extract_metadata)
pack.tool(name="form.extract")(_tools.extract_form)
pack.tool(name="outline.extract")(_tools.extract_outline)

__all__ = ["PdfParser", "form", "metadata", "outline", "pack", "text"]
