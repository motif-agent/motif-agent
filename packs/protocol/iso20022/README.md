# tystio.packs.iso20022

ISO 20022 protocol pack for [tystio-agent](https://github.com/motif-agent/motif-agent): pain.001, pacs.008, camt.053 and pain.002 payment messages, with IBAN, BIC and LEI checks.

```bash
pip install "tystio-agent[iso20022]"
```

```python
from tystio.packs import iso20022
```

The pack ships in `tystio-packs`; the `iso20022` extra installs it and its third-party packages.
