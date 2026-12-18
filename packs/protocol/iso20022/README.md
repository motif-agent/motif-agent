# motif.packs.iso20022

ISO 20022 protocol pack for [motif-agent](https://github.com/motif-agent/motif-agent): pain.001, pacs.008, camt.053 and pain.002 payment messages, with IBAN, BIC and LEI checks.

```bash
pip install "motif-agent[iso20022]"
```

```python
from motif.packs import iso20022
```

The pack ships in `motif-packs`; the `iso20022` extra installs it and its third-party packages.
