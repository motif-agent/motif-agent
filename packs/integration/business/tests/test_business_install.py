import importlib.util
import sys

import pytest

from tystio.packs.business import _http


def test_without_httpx2_the_import_names_the_extra(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(sys.modules, "httpx2", None)
    spec = importlib.util.spec_from_file_location("business_http_without_httpx2", _http.__file__)
    assert spec is not None and spec.loader is not None
    hint = r"pip install 'tystio-agent\[business\]'"
    with pytest.raises(ModuleNotFoundError, match=hint) as raised:
        spec.loader.exec_module(importlib.util.module_from_spec(spec))
    assert raised.value.name == "httpx2"
