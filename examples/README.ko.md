# 예제

각 예제는 `tystio-agent`만 설치하면 혼자 실행됩니다. API 키, 데이터베이스, 네트워크가 필요 없습니다. 저장소 루트에서 실행합니다.

```bash
python examples/01_hello_tystio.py
```

`tests/project/test_project_examples.py`가 모든 예제를 실행해 아래 출력과 비교합니다.

## [01_hello_tystio.py](01_hello_tystio.py): Hello Tystio

첫 실행: 로컬 모델이 답하고, 검사를 통과한 답은 공개하고 빈 답은 막습니다.

보호 범위: 모델 호출은 에이전트가 선언한 경로로만 허가되고, 답은 `answer.present`를 통과해야 공개됩니다.

```text
release ok {'answer': 'refunds'}
block failed:answer.present None
```

## [02_verify_existing_answer.py](02_verify_existing_answer.py): Verify an existing answer

이미 있는 에이전트의 전달 경계에 `OutputGate`를 둡니다. 에이전트 코드는 바꾸지 않습니다. 에이전트가 찾아온 출처를 증거로 넘기면, 출처를 인용한 답은 공개하고, 출처와 다른 답은 막고, 출처가 없는 답은 판단할 수 없어 보류합니다.

보호 범위: 공개 판단만 보호합니다. 답 작성이나 티켓 메모 기록처럼 전달 전에 에이전트가 하는 일은 중재하지 않으며 게이트의 판단과 상관없이 일어납니다. 게이트를 빼려면 `answer`를 다시 바로 전달하면 됩니다.

```text
refunds released: Refunds are available for 30 days.
shipping withheld: block failed:answer.quoted
warranty withheld: abstain unknown:answer.quoted
ticket notes written before the gate: ['refunds', 'shipping', 'warranty']
```

## [03_grounded_answer.py](03_grounded_answer.py): Grounded answer

출처에 있는 인용만 공개하고, 근거 없는 답은 보류합니다.

보호 범위: `ctx.release`에 넘긴 근거로 한 공개 판단입니다.

```text
'within 30 days': release ok
'within 90 days': block failed:answer.quoted
```

## [04_controlled_tool_execution.py](04_controlled_tool_execution.py): Controlled tool execution

에이전트가 부를 수 있는 도구 경로를 선언합니다. 그 밖의 호출은 도구가 실행되기 전에 거부됩니다.

보호 범위: `ctx.call`로 부른 도구 호출입니다. 코드가 도구를 직접 부르면 중재하지 않습니다.

```text
read confirmed
delete denied: node_scope
tickets deleted by the tool: []
```

## [05_uncertain_payment.py](05_uncertain_payment.py): Uncertain payment recovery

결제 제공자가 결제를 반영한 뒤 응답이 끊깁니다. 저널은 `unknown`으로 기록하고 같은 키의 두 번째 결제를 거부하며, 운영자가 확인한 결과를 기록합니다.

보호 범위: 기록된 효과 키의 중복 실행입니다. 개발 모드의 메모리 저널은 프로세스가 끝나면 사라지므로 운영에서는 영속 저널을 씁니다.

```text
first attempt: charge unknown
second attempt: refused: this payment is already recorded
provider charges: [('P-7', 1200)]
operator resolution: confirmed
```

## [06_runtime_without_app.py](06_runtime_without_app.py): Runtime without an app

이미 있는 요청 처리 코드가 수명 주기를 그대로 가진 채, `App` 없이 요청마다 `Runtime` 실행을 엽니다. 실행 안에서 에이전트의 모델 호출은 중재되고, 선언하지 않은 티켓 삭제는 도구가 실행되기 전에 거부됩니다. 런타임을 닫으면 새 실행을 거부합니다.

보호 범위: `runtime.run` 안에서 `ctx`로 한 호출만 보호합니다. 요청 처리 코드가 `lookup_customer`를 바로 부르는 호출은 중재하지 않습니다.

```text
req-1: acme: ticket T-1 is waiting on the customer
req-2 denied: node_scope
tickets deleted by the tool: []
customer lookups outside Tystio: ['T-1', 'T-2']
req-3 after close: refused
```

## 브라우저 예제

[browser/](browser/) 아래 두 페이지는 Pyodide로 브라우저 안에서 Tystio를 실행합니다. 방문자는 누가 답할지 고릅니다. 방문자 자신의 Claude 계정으로 Claude가 답하거나, 계정 없이 도는 규칙 엔진이 답합니다. 어느 쪽이든 송출 게이트가 규정 데이터로 답을 다시 계산해 통과한 것만 보여 줍니다. 시연 스위치는 답을 일부러 망가뜨려 게이트가 막는 모습을 보여 줍니다.

| 페이지 | 바로 해 보기 | 검사하는 것 |
|---|---|---|
| [flight_claim](browser/flight_claim/README.ko.md) | [Flight delay compensation](https://claude.ai/artifact/ReFBBVJLxV1iggpmSYH5mZ) (영어) | 지연·결항·탑승 거부 항공편의 EU261, UK261 보상: 규정 인용, 다시 계산한 금액, 송출된 금액을 적어야 하는 청구 편지 |
| [yearend](browser/yearend/README.ko.md) | [연말정산 공제 찾기](https://claude.ai/artifact/LvgHQ8N1pLjkkb7oHTVwZr) (한국어) | 2025년 귀속 연말정산 공제(월세, 의료비, 연금계좌, 부양가족): 항목마다 조문 인용, 다시 계산한 금액, 보여 주는 내용에 주민등록번호가 없는지 |

예제마다 README에 검사 항목, 시연 스위치, 예상 결과, 파일을 적었습니다. 각 페이지에서도 여기 코드로 가는 링크가 있습니다.

`python scripts/build_browser_examples.py`는 이 릴리스로 각 페이지의 파일을 `dist/browser/<페이지>/`에 씁니다. 페이지, 앱 코드, 규정 데이터, manifest, 에이전트 뷰어, Tystio 소스입니다. Pyodide 0.27.7은 그 옆 `pyodide/`에서 제공하며 빌드하지 않습니다. `tests/project/test_project_browser_examples.py`가 두 앱을 규칙 엔진으로 실행하고 모든 시연 스위치를 확인합니다.

두 페이지는 프로토타입이며 법률·세무 자문이 아닙니다. 연말정산 조문은 요지이며 아직 법제처 원문과 대조하지 않았습니다.
