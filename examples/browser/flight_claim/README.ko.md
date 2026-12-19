<p align="right"><a href="README.md">English</a> · <b>한국어</b></p>

# 항공편 지연 보상

**바로 해 보기:** [Flight delay compensation](https://claude.ai/artifact/ReFBBVJLxV1iggpmSYH5mZ)

지연·결항·초과 예약된 항공편이 EU261이나 UK261에 따라 정액 보상을 받을 수 있는지 판단하고, 대권 거리로 금액을 계산해 청구 편지까지 써 주는 휴대폰용 페이지입니다. 결과는 탑승권 모양으로 나오고, 송출 게이트가 VERIFIED나 BLOCKED 도장을 찍습니다. 모든 계산은 브라우저 안의 Python(Pyodide)에서 돕니다. 화면은 영어입니다.

## 누가 답하나

- **Claude agent**: 방문자 자신의 Claude 계정으로 Claude가 답합니다. 페이지 도구 `lookup_airport`, `great_circle_km`을 씁니다. 처음 실행할 때 방문자에게 허락을 묻습니다.
- **Rules (offline)**: 계정과 네트워크 없이 규칙 엔진이 답합니다. Claude를 쓸 수 없으면 페이지가 이쪽으로 바꿉니다.

어느 쪽이든 Tystio는 답을 믿지 않습니다. 규정 데이터로 다시 계산해 통과한 것만 보여 줍니다.

## Tystio가 검사하는 것

| 에이전트 | 요구 차원 | 검증기 | 막는 경우 |
|---|---|---|---|
| `flight_claim` | `claim.citation` | `regulation-quote` | 인용문이 해당 조문에 글자 그대로 없거나 인용이 없을 때 |
| `flight_claim` | `claim.amount` | `recompute` | 적용 규정, 거리(±1km), 금액이 따로 다시 계산한 값과 다를 때 |
| `claim_letter` | `letter.consistent` | `letter-matches-claim` | 편지가 송출된 청구와 다른 금액을 요구할 때 |

편지 에이전트는 청구가 송출된 뒤에만 돌고, 송출된 청구가 그 증거가 됩니다. 검증기는 규칙 엔진을 가져오지 않습니다. `rules.json`의 조문 수치와 증거로 넘긴 공항 좌표만 읽습니다.

**Agent** 탭은 Tystio 에이전트 뷰어로 선언된 구조를 보여 주고, 실행 패널에서 에이전트를 페이지 안에서 돌릴 수 있습니다. **Logs** 탭은 실행마다의 감사 이벤트를 보여 줍니다. 블록, 허가된 모델 호출, 검증기별 판정과 영수증, 송출 결정이 순서대로 남습니다.

## 시연 스위치

| 스위치 | 결과 |
|---|---|
| 없음 (샘플: DUB → ATH, EU 항공사, 3시간 40분 지연) | 청구 VERIFIED, EU261, 2,876km, €400, 편지 VERIFIED |
| Always claim the top amount | 청구 BLOCKED, `amount_mismatch` (€600 청구, 재계산 €400) |
| Quote a sentence the regulation does not contain | 청구 BLOCKED, `quote_mismatch` |
| Put a higher amount in the letter | 청구 VERIFIED, 편지 BLOCKED, `letter_amount` |

## 파일

| 파일 | 내용 |
|---|---|
| [`flight.py`](flight.py) | 여정 입력, 규칙 엔진, Claude 프롬프트, 검증기, 에이전트, 런타임 |
| [`rules.json`](rules.json) | 조문 텍스트와 검증기가 다시 계산할 때 쓰는 수치 |
| [`airports.json`](airports.json) | 공항별 IATA 코드, 이름, 도시, 국가, 좌표 |
| [`index.html`](index.html) | 페이지: 입력 폼, 탑승권, Claude 도구, Pyodide 로더 |
| [`../devtools.js`](../devtools.js) | Agent, Logs 탭. 연말정산 예제와 함께 씁니다 |

## 빌드와 시험

```bash
python scripts/build_browser_examples.py flight_claim
uv run pytest tests/project/test_project_browser_examples.py
```

빌드는 이 릴리스로 페이지 파일을 `dist/browser/flight_claim/`에 씁니다. Pyodide 0.27.7은 그 옆 `pyodide/`에서 제공하며 빌드하지 않습니다. 시험은 규칙 엔진 경로, 모든 시연 스위치, 뷰어 실행 패널을 돌리고, 묶은 Tystio 소스가 지금 저장소와 같은지 확인합니다.

## 출처와 한계

프로토타입이며 법률 자문이 아닙니다. 항공사가 불가항력을 입증하면 보상하지 않아도 되고, 한 항공편에 한 번만 청구할 수 있습니다. 규정 원문은 [legislation.gov.uk](https://www.legislation.gov.uk/eur/2004/261/contents)에서 인용했고, 장시간 지연에 관한 EU 판례(Sturgeon)는 요지입니다. EEA 국가와 스위스는 EU로 봅니다. 공항 데이터는 [OurAirports](https://ourairports.com/data/)입니다. 샘플 승객, 편명 `ZZ 2610`, 예약 번호는 지어낸 값입니다.
