# 예제

각 예제는 `motif-agent`만 설치하면 혼자 실행됩니다. API 키, 데이터베이스, 네트워크가 필요 없습니다. 저장소 루트에서 실행합니다.

```bash
python examples/01_hello_motif.py
```

`tests/project/test_project_examples.py`가 모든 예제를 실행해 아래 출력과 비교합니다.

## [01_hello_motif.py](01_hello_motif.py): Hello Motif

첫 실행: 로컬 모델이 답하고, 검사를 통과한 답은 공개하고 빈 답은 막습니다.

보호 범위: 모델 호출은 에이전트가 선언한 경로로만 허가되고, 답은 `answer.present`를 통과해야 공개됩니다.

```text
release ok {'answer': 'refunds'}
block failed:answer.present None
```

## [02_verify_existing_answer.py](02_verify_existing_answer.py): Verify an existing answer

이미 있는 서비스가 만든 답 앞에 `OutputGate`를 둡니다. 서비스 코드는 바꾸지 않습니다.

보호 범위: 공개 판단만 보호합니다. 기존 서비스가 직접 하는 호출은 중재하지 않습니다.

```text
refunds released: Refunds are available for 30 days.
warranty withheld: block failed:answer.present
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
