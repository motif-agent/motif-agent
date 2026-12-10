import inspect

import pytest

from motif.agent.core.assurance.receipt import ReceiptAuthority
from motif.agent.core.mediation.kernel import Kernel
from motif.agent.core.mediation.labels import LabelAuthority, LabelTracker


@pytest.mark.parametrize("owner", [Kernel, LabelTracker, LabelAuthority, ReceiptAuthority])
def test_open_runs_is_a_required_keyword(owner: type) -> None:
    parameter = inspect.signature(owner).parameters["open_runs"]
    assert parameter.kind is inspect.Parameter.KEYWORD_ONLY
    assert parameter.default is inspect.Parameter.empty


def test_a_tracker_without_the_runtime_open_runs_is_refused() -> None:
    with pytest.raises(TypeError, match="open_runs"):
        LabelTracker()  # type: ignore[call-arg]
