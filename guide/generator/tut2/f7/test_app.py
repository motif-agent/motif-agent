from motif.agent.sdk.testing import Scripted
from fastapi.testclient import TestClient

from app import create_api


def test_the_model_never_sees_the_phone_number() -> None:
    model = Scripted({"text": "확인했습니다."})
    client = TestClient(create_api(model))
    response = client.post("/answer", json={"question": "제 번호 010-1234-5678로 연락 주세요"})
    assert response.json()["decision"] == "release"
    assert "010-1234-5678" not in model.requests[0]["question"]


def test_an_answer_with_an_email_is_blocked() -> None:
    model = Scripted({"text": "담당자 메일은 hr@example.com 입니다."})
    client = TestClient(create_api(model))
    body = client.post("/answer", json={"question": "담당자가 누구인가요?"}).json()
    assert body["decision"] == "block"
    assert body["answer"] is None
    assert body["diagnostics"] == ["pii_found"]
