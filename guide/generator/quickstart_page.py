QS = os.path.join(EXAMPLES, "quickstart")

QS_SVG = """
<figure class="diagram"><svg viewBox="0 0 1000 540" role="img" aria-label="퀵스타트 아키텍처">
<defs><marker id="ahq" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" class="ah"/></marker></defs>
<rect x="690" y="20" width="290" height="200" rx="12" class="g-app"/>
<text x="706" y="44" class="t-h">프로필로 켜는 서비스</text>
<rect x="20" y="226" width="140" height="64" rx="8" class="bx"/><text x="90" y="254" class="t-c">개발자 · curl</text><text x="90" y="274" class="t-s">localhost:8443</text>
<rect x="200" y="208" width="180" height="100" rx="8" class="bx"/><text x="290" y="236" class="t-c">gateway (Caddy)</text><text x="290" y="258" class="t-s">:8443 · tls internal</text><text x="290" y="278" class="t-s">Bearer 키 확인</text><text x="290" y="298" class="t-s">본문 64KB 제한</text>
<rect x="430" y="40" width="210" height="66" rx="8" class="bx"/><text x="535" y="66" class="t-c">keys-init (1회)</text><text x="535" y="88" class="t-s">키 생성 · 번들 서명·갱신</text>
<rect x="430" y="190" width="210" height="136" rx="8" class="bx hl"/><text x="535" y="218" class="t-c">agent :8080</text><text x="535" y="242" class="t-s">SECURE 런타임 · FastAPI</text><text x="535" y="262" class="t-s">효과 저널 (agent-data)</text><text x="535" y="282" class="t-s">/v1/answer · /readyz</text><text x="535" y="302" class="t-s">read-only · uid 10001</text>
<rect x="430" y="410" width="210" height="66" rx="8" class="bx"/><text x="535" y="436" class="t-c">evaluator (1회)</text><text x="535" y="458" class="t-s">골든셋 실행 → gate</text>
<rect x="706" y="60" width="258" height="60" rx="8" class="bx"/><text x="835" y="86" class="t-c">jaeger :16686</text><text x="835" y="106" class="t-s">observability · OTLP 4318·4317</text>
<rect x="706" y="140" width="258" height="60" rx="8" class="bx"/><text x="835" y="166" class="t-c">backup (1회)</text><text x="835" y="186" class="t-s">ops · pg_dump · 저널 tar</text>
<rect x="720" y="300" width="230" height="86" rx="8" class="bx"/><text x="835" y="326" class="t-c">postgres</text><text x="835" y="348" class="t-s">agent.audit_events</text><text x="835" y="368" class="t-s">agent_audit · agent_eval 역할</text>
<rect x="720" y="440" width="230" height="56" rx="8" class="bx"/><text x="835" y="466" class="t-c">eval-reports 볼륨</text><text x="835" y="484" class="t-s">report.md · gate.json</text>
<path d="M160 258 H196" class="ar" marker-end="url(#ahq)"/>
<path d="M380 258 H426" class="ar" marker-end="url(#ahq)"/><text x="386" y="250" class="t-s2">HTTP</text>
<path d="M535 106 V186" class="ar dash" marker-end="url(#ahq)"/><text x="544" y="150" class="t-s2">agent-keys :ro</text>
<path d="M640 226 C672 226 672 90 702 90" class="ar" marker-end="url(#ahq)"/><text x="650" y="176" class="t-s2">OTLP</text>
<path d="M640 290 C680 290 680 330 716 330" class="ar" marker-end="url(#ahq)"/><text x="652" y="322" class="t-s2">INSERT</text>
<path d="M535 410 V330" class="ar" marker-end="url(#ahq)"/><text x="544" y="374" class="t-s2">HTTP · X-Request-Id</text>
<path d="M640 443 C680 443 680 370 716 370" class="ar" marker-end="url(#ahq)"/><text x="652" y="420" class="t-s2">SELECT</text>
<path d="M640 462 H716" class="ar" marker-end="url(#ahq)"/>
<path d="M835 200 V296" class="ar dash" marker-end="url(#ahq)"/><text x="844" y="252" class="t-s2">pg_dump</text>
</svg><figcaption>실선은 요청·데이터 흐름, 점선은 볼륨 공유와 백업입니다. 오른쪽 위 두 서비스는 프로필을 켤 때만 뜹니다. 호스트에 여는 포트는 게이트웨이 하나이고, Jaeger UI는 켰을 때 127.0.0.1에만 열립니다.</figcaption></figure>
"""

QUICKSTART = doc("dep", "운영", "Docker Compose로 보안 구성 실행하기", "명령 몇 개로 SECURE 에이전트와 게이트웨이, 감사 DB, 평가까지 함께 띄웁니다. 기본은 경량 구성이고, 트레이스(Jaeger)와 백업은 프로필로 켭니다. 코드는 examples 저장소의 <code>examples/quickstart</code>입니다.",
    "<h2>실행</h2>"
    + shell("cd examples/quickstart\n./init-env.sh\ndocker compose up -d\ndocker compose ps -a")
    + "<p><code>init-env.sh</code>는 <code>.env</code>가 없을 때만 비밀번호와 API 키를 무작위로 만들어 씁니다(권한 0600). compose는 이 값을 기본값 없이 읽으므로 <code>.env</code> 없이 띄우면 시작 전에 멈춥니다.</p>"
    + "<p>저장소 루트가 빌드 컨텍스트이고, 앱 이미지는 <code>motif-agent[asymmetric,otel]==0.1.0</code>과 FastAPI, psycopg, OTel 패키지, <code>agent-evaluation</code>(GitHub 아카이브, 커밋 고정)을 설치합니다. motif-agent가 PyPI에 올라가기 전에는 motif-agent 저장소에서 만든 휠(<code>uv build --wheel</code>)을 <code>examples/quickstart/wheels/</code>에 넣고 빌드합니다. 끝나면 평가 작업이 한 번 돌고 종료 코드로 게이트 결과를 남깁니다.</p>"
    + shell("docker compose logs evaluator")
    + "<p>케이스마다 <code>&lt;case_id&gt;: &lt;decision&gt;</code> 한 줄, 내보낸 감사 기록 수, 게이트 리포트가 차례로 나오고 마지막 줄은 <code>examples/quickstart/evaluate.py: gate: exit &lt;코드&gt;, reports in /reports/&lt;시각&gt;</code>입니다.</p>"
    + "<h2>아키텍처</h2>" + QS_SVG
    + table(["서비스", "프로필", "하는 일"], [
        ["<code>gateway</code>", "기본", "Caddy. <code>https://&lt;GATEWAY_HOST&gt;:&lt;GATEWAY_PORT&gt;</code>(기본 <code>localhost:8443</code>, <code>tls internal</code>). <code>/v1/answer</code>는 <code>Authorization: Bearer &lt;GATEWAY_API_KEY&gt;</code>가 맞아야 지나가고 아니면 401, <code>/healthz</code>·<code>/readyz</code>는 키 없이 엽니다. 본문이 64KB를 넘으면 413입니다"],
        ["<code>agent</code>", "기본", "배포 예제의 SECURE 런타임 + Postgres 감사 저장소(fail-closed). 시연 모델(<code>AGENT_MODEL_BACKEND=demo</code>)은 질문에 \"담당자\"가 있으면 이메일을 흘려 차단 동작을 보여 줍니다. <code>OTEL_EXPORTER_OTLP_ENDPOINT</code>가 비어 있으면 OTel 없이 뜹니다. 포트를 호스트에 열지 않습니다"],
        ["<code>postgres</code>", "기본", "<code>agent</code> DB의 <code>audit_events</code>. <code>agent_audit</code>는 INSERT만, <code>agent_eval</code>은 SELECT만 가집니다(<code>config/postgres-init.sh</code>)"],
        ["<code>keys-init</code>", "기본(1회)", "서비스 키가 없으면 만들고 번들 <code>support-policy@1</code>을 서명합니다. 번들이 soft 만료(7일)를 넘었으면 다음 버전으로 다시 서명합니다. 발급자 키는 <code>agent-issuer</code> 볼륨에만 둡니다"],
        ["<code>evaluator</code>", "기본(1회)", "<code>config/golden.jsonl</code> 케이스를 HTTP로 실행하고 감사 기록을 Postgres에서 내보내 <code>agent-evaluation</code> <code>run</code>·<code>gate</code>(<code>config/policy.yaml</code>)를 돌립니다. 리포트는 <code>eval-reports</code> 볼륨의 <code>&lt;시각&gt;/</code>에 남습니다"],
        ["<code>backup</code>", "<code>ops</code>(1회)", "<code>pg_dump</code>와 <code>agent-data</code>(효과 저널·앵커) tar를 <code>backups</code> 볼륨에 쓰고 <code>BACKUP_KEEP_DAYS</code>일 지난 백업을 지웁니다(<code>config/backup.sh</code>)"],
        ["<code>jaeger</code>", "<code>observability</code>", "Jaeger v2 all-in-one(<code>jaegertracing/jaeger:2.10.0</code>). 에이전트는 OTLP HTTP(4318), 게이트웨이는 OTLP gRPC(4317)로 보냅니다. UI는 <code>http://localhost:16686</code>이고 트레이스는 메모리에만 둡니다"]])
    + "<h2>기동 순서와 생명주기</h2>"
    + table(["단계", "서비스", "다음 단계로 가는 조건"], [
        ["1", "postgres, keys-init (jaeger)", "Postgres healthcheck 통과, <code>keys-init</code> 성공 종료(<code>service_completed_successfully</code>)"],
        ["2", "agent", "<code>/readyz</code> 200: SECURE이고 감사 DB에 연결됨"],
        ["3", "gateway, evaluator", "게이트웨이는 상시 실행, 평가는 한 번 실행 후 게이트 결과로 종료"]])
    + "<ul class='plain'><li><b>프로필:</b> <code>observability</code>를 켜면 에이전트는 Jaeger가 뜬 뒤 시작합니다(<code>required: false</code>라 끄면 기다리지 않습니다).</li>"
    "<li><b>재시작:</b> 상시 서비스는 <code>unless-stopped</code>, 1회 작업은 <code>no</code>입니다. 모든 서비스는 로그를 10MB×3개로 돌리고 메모리 상한을 둡니다.</li>"
    "<li><b>종료:</b> <code>agent</code>는 30초(<code>stop_grace_period</code>) 안에 저널을 닫고, OTel을 쓰면 내보내기를 비운 뒤 감사 연결을 닫습니다.</li>"
    "<li><b>데이터:</b> <code>docker compose down</code>은 볼륨을 남깁니다. 다시 올리면 키·저널·감사 데이터가 이어집니다. <code>down -v</code>는 모두 지웁니다.</li></ul>"
    + "<h2>확인하기</h2><p>요청은 게이트웨이를 지나야 합니다. API 키는 <code>.env</code>의 <code>GATEWAY_API_KEY</code>입니다. 인증서는 Caddy 내부 CA라 <code>-k</code>를 붙입니다.</p>"
    + shell("curl -sk https://localhost:8443/readyz\nKEY=$(grep '^GATEWAY_API_KEY=' .env | cut -d= -f2)\ncurl -sk -X POST https://localhost:8443/v1/answer -H \"Authorization: Bearer $KEY\" \\\n  -H 'Content-Type: application/json' -H 'X-Request-Id: demo-1' -d '{\"question\":\"연차는 며칠인가요?\"}'")
    + "<p><code>/readyz</code>는 배포 예제의 판정(<code>posture</code>, <code>policy</code>, <code>execution_denied</code>, <code>disabled</code>, <code>draining</code>)에 감사 DB 연결(<code>audit_reachable</code>)을 더합니다. 답에는 <code>run_id</code>(<code>req-demo-1</code>), <code>decision</code>, <code>reason</code>, <code>answer</code>, <code>diagnostics</code>가 들어갑니다.</p>"
    + "<h2>트레이스 켜기</h2><p><code>.env</code>에 <code>COMPOSE_PROFILES=observability</code>와 <code>TRACING=on</code>을 넣고 다시 <code>up</code>합니다. 클라이언트 <code>traceparent</code> → <code>gateway</code> span → <code>POST /v1/answer</code>(FastAPI) → <code>agent.run</code> → <code>agent.block</code>·<code>agent.operation</code>·<code>agent.verification</code>이 한 trace가 되고, 감사 이벤트에도 같은 <code>trace_id</code>·<code>span_id</code>가 남습니다. <code>/healthz</code>·<code>/readyz</code>는 추적하지 않습니다. 프롬프트·응답 본문은 보내지 않습니다.</p>"
    + "<h2>운영 시나리오</h2>"
    + table(["상황", "결과"], [
        ["API 키 없이 <code>/v1/answer</code>", "게이트웨이가 401"],
        ["같은 <code>X-Request-Id</code>로 다시 요청", "409 <code>duplicate_request</code>. <code>agent</code>를 재시작한 뒤에도 같습니다(영속 저널)"],
        ["<code>X-Request-Id</code> 형식 오류", "422 <code>invalid_request_id</code>"],
        ["Postgres 중지", "<code>/readyz</code> 503(<code>audit_reachable: false</code>), 요청은 500 <code>AuditWriteFailed</code>. DB가 돌아오면 다시 연결"],
        ["<code>docker compose run --rm evaluator</code>", "새 배치로 다시 평가"],
        ["<code>docker compose run --rm backup</code>", "<code>backups</code> 볼륨의 <code>&lt;시각&gt;/</code>에 DB 덤프와 저널 tar"]])
    + "<h2>설정</h2><p><code>init-env.sh</code>가 만든 <code>.env</code>를 고칩니다.</p>"
    + table(["변수", "쓰임"], [
        ["<code>GATEWAY_BIND</code>, <code>GATEWAY_PORT</code>, <code>GATEWAY_HOST</code>, <code>GATEWAY_TLS</code>", "게이트웨이 바인딩 주소(기본 127.0.0.1)·포트·호스트 이름·TLS 방식(기본 <code>internal</code>)"],
        ["<code>GATEWAY_API_KEY</code>", "<code>/v1/answer</code>에 필요한 Bearer 키"],
        ["<code>*_PASSWORD</code>", "Postgres 관리자, 감사(<code>agent_audit</code>), 평가(<code>agent_eval</code>) 역할 비밀번호"],
        ["<code>COMPOSE_PROFILES</code>, <code>TRACING</code>, <code>JAEGER_UI_PORT</code>", "프로필(<code>observability</code>, <code>ops</code>)과 트레이싱 스위치, Jaeger UI 포트"],
        ["<code>BACKUP_KEEP_DAYS</code>", "백업 보관 일수"],
        ["<code>PIP_NO_INDEX</code>, <code>AGENT_EVALUATION_SOURCE</code>", "망이 분리된 곳에서는 <code>wheels/</code>에 의존성 휠과 <code>agent-evaluation</code> 휠을 넣고 <code>PIP_NO_INDEX=1 AGENT_EVALUATION_SOURCE=agent-evaluation docker compose build</code>로 빌드"]])
    + "<h2>한계</h2><ul class='plain'>"
    "<li>번들 hard 만료(14일)를 넘기면 <code>agent</code>가 새 실행을 거부합니다. 매일 <code>docker compose run --rm keys-init &amp;&amp; docker compose restart agent</code>처럼 호스트 cron으로 갱신하세요.</li>"
    "<li>게이트웨이에 속도 제한은 없습니다. 감사 기록은 Postgres 한 곳에만 쌓입니다. 저장소의 한계는 <a href=\"#audit\">감사 이벤트</a>에 있습니다.</li>"
    "<li>모델은 시연용입니다. 실제 모델은 <code>AGENT_MODEL_BACKEND</code>(<code>openai</code> 등)로 고르거나 <code>build_runtime(model=...)</code>로 넣습니다(<code>examples/deploy/secure_runtime.py</code>).</li>"
    "<li>컨테이너 스택의 기동 자체는 자동 시험(<code>tests/quickstart</code>)에 들어 있지 않습니다.</li></ul>")
