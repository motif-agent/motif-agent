import pytest

from tystio.agent.sdk import MediationDenied
from tystio.agent.sdk.testing import Scripted
from support import build_app


def test_a_non_empty_answer_is_released():
    model = Scripted({"answer": "Refunds are accepted within 30 days."})
    app = build_app(model.__call__)
    result = app.run("answer")
    assert result.decision == "release"
    assert result.value == {"answer": "Refunds are accepted within 30 days."}
    assert model.requests == [{"question": "refunds"}]


def test_an_empty_answer_is_blocked():
    app = build_app(Scripted({"answer": ""}).__call__)
    result = app.run("answer")
    assert result.decision == "block"
    assert result.reason == "failed:answer.present"
    assert result.value is None


def test_a_route_outside_the_scope_is_denied_before_the_model_runs():
    model = Scripted({"answer": "unused"})
    app = build_app(model.__call__)
    app.model("backup", model.__call__)
    with pytest.raises(MediationDenied) as denied:
        app.run("answer", route="backup")
    assert denied.value.reason == "node_scope"
    assert model.requests == []
