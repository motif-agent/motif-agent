# tystio.packs.pdf

PDF format pack for [tystio-agent](https://github.com/motif-agent/motif-agent): text, metadata, form fields and outlines from PDF documents.

```bash
pip install "tystio-agent[pdf]"
```

```python
from tystio.packs import pdf
```

It reads PDFs with [pypdf](https://pypi.org/project/pypdf/) (BSD) under hard limits on size,
pages, decoded streams and text, and never fetches external resources or runs JavaScript.

The pack ships in `tystio-packs`; the `pdf` extra installs it and its third-party packages.
