# 배포 예제

[English](README.md)

노트북에서 컨테이너 묶음으로 옮겨도 에이전트 코드는 그대로입니다. 달라지는 것은 감사 기록, 효과 기록, 스팬을 어디에 저장하는지와 각 포트에 누가 접근할 수 있는지입니다.

| 단계 | 실행 방식 | 감사 | 효과 저널 | 스팬 | 위치 |
|---|---|---|---|---|---|
| 로컬 | Python CLI | `.tystio/audit.jsonl` | 메모리 | `.tystio/spans.jsonl` | [로컬](#로컬) |
| Docker Compose | 컨테이너의 FastAPI | 볼륨의 JSON Lines | PostgreSQL | OTLP로 Collector를 거쳐 Jaeger | [`docker/`](docker) |

클라우드 템플릿(EC2, ECS Fargate, Lambda, Bedrock AgentCore, EKS)은 이 저장소에 없습니다.

## 로컬

```bash
python -m pip install "tystio-agent[viewer,otel-file]==0.4.0"
```

`App.development()`는 감사 이벤트를 `.tystio/audit.jsonl`에 쓰고, `otel-file` extra가 있으면 스팬을 `.tystio/spans.jsonl`에 씁니다. 실행 하나는 `tystio-agent trace --spans .tystio/spans.jsonl --run <run_id> --format tree`로 다시 읽습니다. `tystio-agent dev --app module:factory`는 실행 버튼이 있는 뷰어를 `127.0.0.1`에서만 엽니다. 가이드의 시작하기 페이지가 여기서 출발합니다.

## Docker Compose

Compose v2가 있는 Docker가 필요합니다. 저장소 루트에서 실행합니다.

```bash
git clone https://github.com/motif-agent/motif-agent.git
cd tystio-agent
docker compose -f deploy/docker/compose.yaml up -d --build --wait
```

| 서비스 | 역할 | 호스트 포트 |
|---|---|---|
| `agent-api` | [`docker/service.py`](docker/service.py)의 FastAPI 앱: 에이전트 두 개, 로컬 FAQ 모델, 환불 도구 | `127.0.0.1:8000` |
| `viewer` | 앱 매니페스트로 만든 정적 뷰어 페이지. 실행 엔드포인트가 없습니다 | `127.0.0.1:8080` |
| `collector` | OpenTelemetry Collector: `agent-api`의 OTLP/HTTP를 받아 Jaeger로 보냅니다 | 없음 |
| `jaeger` | 트레이스 저장(메모리)과 UI | `127.0.0.1:16686` |
| `postgres` | 효과 저널(`agent_effects`, `agent_effect_transitions`) | 없음 |
| `schema` | 저널 테이블을 한 번 만들고 끝납니다 | 없음 |

포트는 `127.0.0.1`에만 열립니다. 모델 API 키는 필요 없습니다.

### 실행해 보기

```bash
curl -i "http://127.0.0.1:8000/answer?topic=refunds"
curl -i "http://127.0.0.1:8000/answer?topic=weather"
curl -i -X POST http://127.0.0.1:8000/refunds/A-100
curl -i -X POST http://127.0.0.1:8000/refunds/A-100
```

| 요청 | 상태 | 이유 |
|---|---|---|
| `topic=refunds` | 200 | `answer.present`를 통과해 답이 출고됩니다 |
| `topic=weather` | 422 | FAQ에 답이 없어 `answer.present`가 실패하고 출고가 막힙니다 |
| 첫 번째 `refunds/A-100` | 200 | 환불 도구가 효과 ID `refund-A-100`으로 한 번 실행됩니다 |
| 두 번째 `refunds/A-100` | 409 | PostgreSQL에 `refund-A-100`이 이미 있습니다. `docker compose restart agent-api` 뒤에도 같습니다 |

모든 응답에 `X-Run-Id`가 붙습니다. 그 실행을 감사 로그에서 읽습니다.

```bash
docker compose -f deploy/docker/compose.yaml exec agent-api \
  tystio-agent trace --audit /data/audit.jsonl --run <X-Run-Id> --format tree
```

- Jaeger: <http://127.0.0.1:16686>, 서비스 `support-agent`. 스팬에는 실행 ID, 경로, 판정이 담기고 인자, 모델 본문, 반환값은 담기지 않습니다.
- 뷰어: <http://127.0.0.1:8080/index.html?manifest=manifest.json>.
- 효과 기록: `docker compose -f deploy/docker/compose.yaml exec postgres psql -U agent -d agent -c "select effect_id, state from agent_effects"`.

멈추고 볼륨까지 지웁니다.

```bash
docker compose -f deploy/docker/compose.yaml down -v
```

### 트레이스 유실과 감사 유실은 따로입니다

스팬은 배치 exporter로 나갑니다. Collector가 멈추면(`docker compose stop collector`) 요청은 그대로 성공하고 감사 이벤트도 기록되며, 그 실행들의 스팬만 사라집니다. 감사는 `/data/audit.jsonl`에 따로 씁니다. 이 개발 posture에서는 감사 쓰기가 실패해도 실행이 멈추지 않습니다. SECURE posture에서는 감사가 fail-closed여서 쓰기가 실패하면 `audit_unavailable`로 출고를 보류합니다.

### 이 데모가 하지 않는 것

- 개발 posture(`TYSTIO_ENV=development`)로 실행합니다. 서명된 정책과 영수증 키가 없고 모든 요청이 기본 주체로 실행됩니다. 서비스로 쓰려면 가이드의 운영 런타임 페이지처럼 SECURE 앱을 만들고 `install`에 `principal=`을 넘깁니다.
- 인증, TLS, 리버스 프록시가 없습니다. 포트를 루프백에 두거나 인증하는 프록시를 앞에 둡니다.
- 데이터베이스 비밀번호는 데모 값입니다. 바꾸려면 처음 `up` 하기 전에 `POSTGRES_PASSWORD`를 설정합니다.
- 감사 로그는 볼륨 하나의 파일이므로 감사 볼륨 하나에 `agent-api` 복제본 하나를 둡니다. 복제본을 늘리려면 복제본마다 자기 디스크에 `OutboxAuditSink`를 두고, 별도 작업으로 `OutboxShipper(path, insert)`를 돌려 PostgreSQL 같은 중앙 저장소로 기록을 옮깁니다.
- `tystio-agent dev`를 컨테이너에서 열지 않습니다. 그 페이지는 에이전트를 실행할 수 있어서 루프백에만 바인딩합니다. 이 묶음은 대신 정적 페이지를 엽니다.
- 메트릭, Prometheus, Grafana는 없습니다. 앱은 스팬만 보냅니다.

### 파일

| 파일 | 용도 |
|---|---|
| `docker/Dockerfile` | 이 체크아웃을 `fastapi`, `postgres`, `otel-file`, `viewer` extra와 `uvicorn`, OTLP/HTTP exporter와 함께 설치합니다. root가 아닌 사용자로 실행합니다. |
| `docker/compose.yaml` | 위 서비스들입니다. |
| `docker/collector.yaml` | Collector 파이프라인: OTLP/HTTP로 받아 OTLP/gRPC로 Jaeger에 보냅니다. |
| `docker/service.py` | 앱입니다. tracer provider는 표준 변수 `OTEL_SERVICE_NAME`, `OTEL_EXPORTER_OTLP_ENDPOINT`를 읽습니다. |
