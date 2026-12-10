# motif.packs.iso20022

ISO 20022 protocol pack for [motif-agent](https://github.com/motif-agent/motif-agent): pain.001, pacs.008, camt.053 and pain.002 payment messages, with IBAN, BIC and LEI checks.

```bash
pip install "motif-agent[iso20022]"
```

```python
from motif.packs import iso20022
```

The pack ships inside `motif-agent`; the `iso20022` extra adds only the third-party packages it needs.
