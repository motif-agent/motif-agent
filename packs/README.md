# tystio-packs

Language, locale, format, protocol, integration, domain and governance packs for [tystio-agent](https://github.com/motif-agent/motif-agent).

Install the packs through the core's extras, which pin the matching `tystio-packs` version:

```bash
pip install 'tystio-agent[ko,pdf]'
```

Every pack registers itself under the `tystio.packs` entry point group, so `tystio-agent pack list` shows all of them once `tystio-packs` is installed. A pack extra such as `pdf` adds only the third-party packages that pack needs; `all` adds the packages of every pack.

| Group | Packs |
|---|---|
| language | `en`, `ja`, `ko`, `zh` |
| locale | `cn`, `jp`, `kr`, `us` |
| format | `docx`, `hwpx`, `pdf`, `pptx`, `xlsx` |
| domain | `finance` |
| governance | `antimoneylaundering`, `privacy` |
| integration | `business`, `dart`, `ecos`, `kosis` |
| protocol | `iso20022` |

The guide's [pack reference](https://motif-agent.github.io/motif-agent/#pack-reference) describes each pack. `tystio-packs` and `tystio-agent` are released together with the same version.
