# motif.packs.pdf

PDF format pack for [motif-agent](https://github.com/motif-agent/motif-agent): text, metadata, form fields and outlines from PDF documents.

```bash
pip install "motif-agent[pdf]"
```

```python
from motif.packs import pdf
```

It reads PDFs with [pypdf](https://pypi.org/project/pypdf/) (BSD) under hard limits on size,
pages, decoded streams and text, and never fetches external resources or runs JavaScript.

The pack ships inside `motif-agent`; the `pdf` extra adds only the third-party packages it needs.
