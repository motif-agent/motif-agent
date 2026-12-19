# Deployment examples

[한국어](README.ko.md)

The agent code stays the same from a laptop to a container stack. What changes is where audit records, effect records and spans are stored, and who can reach each port.

| Level | Runs as | Audit | Effect journal | Spans | Here |
|---|---|---|---|---|---|
| Local | Python CLI | `.tystio/audit.jsonl` | in memory | `.tystio/spans.jsonl` | [Local](#local) |
| Docker Compose | FastAPI in a container | JSON Lines on a volume | PostgreSQL | OTLP to a Collector, then Jaeger | [`docker/`](docker) |

Cloud templates (EC2, ECS Fargate, Lambda, Bedrock AgentCore, EKS) are not in this repository.

## Local

```bash
python -m pip install "tystio-agent[viewer,otel-file]==0.4.0"
```

`App.development()` writes audit events to `.tystio/audit.jsonl` and, with the `otel-file` extra, spans to `.tystio/spans.jsonl`. Read a run back with `tystio-agent trace --spans .tystio/spans.jsonl --run <run_id> --format tree`. `tystio-agent dev --app module:factory` serves the viewer with a run button on `127.0.0.1` only. The guide's getting-started page starts from here.

## Docker Compose

Needs Docker with Compose v2. Run from the repository root:

```bash
git clone https://github.com/motif-agent/motif-agent.git
cd tystio-agent
docker compose -f deploy/docker/compose.yaml up -d --build --wait
```

| Service | Role | Host port |
|---|---|---|
| `agent-api` | FastAPI app from [`docker/service.py`](docker/service.py): two agents, a local FAQ model, a refund tool | `127.0.0.1:8000` |
| `viewer` | Static viewer page built from the app's manifest; it has no run endpoint | `127.0.0.1:8080` |
| `collector` | OpenTelemetry Collector: receives OTLP/HTTP from `agent-api`, forwards to Jaeger | none |
| `jaeger` | Trace storage (in memory) and UI | `127.0.0.1:16686` |
| `postgres` | Effect journal (`agent_effects`, `agent_effect_transitions`) | none |
| `schema` | Creates the journal tables once, then exits | none |

Ports are published on `127.0.0.1` only. No model API key is needed.

### Try it

```bash
curl -i "http://127.0.0.1:8000/answer?topic=refunds"
curl -i "http://127.0.0.1:8000/answer?topic=weather"
curl -i -X POST http://127.0.0.1:8000/refunds/A-100
curl -i -X POST http://127.0.0.1:8000/refunds/A-100
```

| Request | Status | Why |
|---|---|---|
| `topic=refunds` | 200 | `answer.present` passed, so the answer is released |
| `topic=weather` | 422 | The FAQ has no answer, `answer.present` failed, the release is blocked |
| first `refunds/A-100` | 200 | The refund tool ran once under effect ID `refund-A-100` |
| second `refunds/A-100` | 409 | PostgreSQL already holds `refund-A-100`, also after `docker compose restart agent-api` |

Every response carries `X-Run-Id`. Read that run from the audit log:

```bash
docker compose -f deploy/docker/compose.yaml exec agent-api \
  tystio-agent trace --audit /data/audit.jsonl --run <X-Run-Id> --format tree
```

- Jaeger: <http://127.0.0.1:16686>, service `support-agent`. Spans carry run IDs, routes and decisions, not arguments, model bodies or return values.
- Viewer: <http://127.0.0.1:8080/index.html?manifest=manifest.json>.
- Effect records: `docker compose -f deploy/docker/compose.yaml exec postgres psql -U agent -d agent -c "select effect_id, state from agent_effects"`.

Stop and delete the volumes:

```bash
docker compose -f deploy/docker/compose.yaml down -v
```

### Trace loss and audit loss are separate

Spans go through a batch exporter. When the Collector is down (`docker compose stop collector`), requests still succeed, audit events are still written, and the spans of those runs are lost. Audit is a separate write to `/data/audit.jsonl`. In this development posture an audit write failure does not stop a run. In the SECURE posture audit is fail-closed: a failed write withholds the release with `audit_unavailable`.

### What this demo leaves out

- It runs in the development posture (`TYSTIO_ENV=development`): no signed policy, no receipt keys, and every request uses the default principal. For a service, build a SECURE app as in the guide's production page and pass `principal=` to `install`.
- There is no authentication, TLS or reverse proxy. Keep the ports on loopback, or put an authenticating proxy in front.
- The database password is a demo value. Set `POSTGRES_PASSWORD` before the first `up` to change it.
- The audit log is a file on one volume, so run one `agent-api` replica per audit volume. To run more replicas, give each one an `OutboxAuditSink` on its own disk and run `OutboxShipper(path, insert)` as a separate job that copies the records into a central store such as PostgreSQL.
- Do not serve `tystio-agent dev` from a container. Its page can run agents, so it binds loopback only; this stack serves the static page instead.
- There are no metrics, Prometheus or Grafana. The app sends spans only.

### Files

| File | Purpose |
|---|---|
| `docker/Dockerfile` | Installs this checkout with the `fastapi`, `postgres`, `otel-file` and `viewer` extras, plus `uvicorn` and the OTLP/HTTP exporter. Runs as a non-root user. |
| `docker/compose.yaml` | The services above. |
| `docker/collector.yaml` | Collector pipeline: OTLP/HTTP in, OTLP/gRPC to Jaeger. |
| `docker/service.py` | The app. The tracer provider reads the standard `OTEL_SERVICE_NAME` and `OTEL_EXPORTER_OTLP_ENDPOINT` variables. |
