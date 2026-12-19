# 변경 기록

## 0.4.0 - 배포 전

코드 검토에서 찾은 결함을 고치고, 큰 모듈을 관심사별로 나누고, 표준 블록의 인자 모양을 통일했습니다. 호환되지 않는 변경이 많아 다음 릴리스는 0.4입니다. PyPI에 올린 바로 앞 버전은 0.2.0입니다. 0.3.0은 배포하지 않았으므로 PyPI에서 설치한 사용자는 아래 0.3.0 절의 변경도 함께 적용합니다. 옮긴 import 경로는 [모듈 경로 이동](#모듈-경로-이동) 표를 보세요. 동작이 달라지는 곳을 영역별로 적습니다.

### 호환되지 않는 변경

- 프로젝트 이름을 Motif에서 Tystio로 바꿨습니다. 배포 이름은 `tystio-agent`, `tystio-packs`(`motif-packs`는 PyPI에 올린 적 없음), 뷰어는 `tystio-viewer>=0.3,<0.4`입니다. import는 `motif.agent`·`motif.packs` 대신 `tystio.agent`·`tystio.packs`, 명령은 `tystio-agent`, 팩 entry point 그룹은 `tystio.packs`, FastAPI 의존성은 `tystio_context`, OTel 속성 함수는 `tystio_attributes`입니다. OTel 계측 이름은 `tystio-agent`, span 속성은 `motif.*` 대신 `tystio.*`(예: `tystio.run_id`)라 0.2가 쓴 span 파일은 `trace`가 실행별로 묶지 못하고 대시보드 질의도 바꿔야 합니다. 개발용 기본 기록 위치는 `.tystio/`이며 옛 `.motif/audit.jsonl`은 `--audit`로 지정하면 읽습니다. 감사 로그·효과 저널·SQLite·Postgres 테이블·영수증·서명 형식에는 이름이 없어 그대로 읽고 검증합니다. 감사 주체 지문의 HMAC 라벨 `motif-audit-principal-v1`은 같은 요청자의 기록이 이어지도록 그대로 둡니다.
- 환경변수 `MOTIF_ENV`는 `TYSTIO_ENV`가 되었습니다. 배포 환경에 남은 `MOTIF_ENV=production`이 개발용 런타임 거부를 조용히 멈추지 않도록, 0.4에서는 `MOTIF_ENV`가 설정되어 있으면 값과 관계없이 DEVELOPMENT 런타임을 만들 때 `SecurityConfigurationError`(`MOTIF_ENV: was renamed to TYSTIO_ENV`)입니다.
- 검사 차원 이름이 `<namespace>.<name>`(소문자) 형식이 아니면 `@app.check`, `@verifier`, `@agent(requires=...)`, `@app.agent(requires=...)`를 선언할 때 `SdkError`입니다. 전에는 첫 실행 때 `RegistryError`가 나서 그 앱의 모든 에이전트가 실패했습니다.
- `decode_bundle`은 번들·레이어·요구 조건·경로 위험도에 이 릴리스가 모르는 필드가 있으면 `BundleRejected(malformed)`로 거부하고, 원인에 `unknown fields [...]`를 남깁니다. 전에는 서명에 들지 않는 필드를 말없이 버렸으므로, 다음 릴리스가 더한 제한을 0.4가 모른 채 적용할 수 있었습니다. 0.2.0과 0.3.0이 쓴 번들은 그대로 읽습니다.
- 효과 저널의 선택 속성(`blocking`, `process_local`, `owner_pid`, `write_many`와 `max_batch`, `max_dispatch_seconds`, `dispatch_settled`, `discard_settled_calls`, `close`)은 `journal_traits(journal)` 한 곳에서 읽고, 선언했는데 형식이 틀리면 기본값으로 넘어가지 않고 런타임을 만들 때 `SecurityConfigurationError`(`JournalContractError`를 감쌈)입니다. 전에는 `blocking = "yes"`나 `max_batch = 0`을 조용히 무시했습니다. 각 속성은 `tystio.agent.ports.journal`의 Protocol(`BlockingJournal`, `ProcessLocalJournal`, `OwnedJournal`, `BatchingJournal`, `DispatchDeadlineJournal`, `SettlementTrackingJournal`, `SettledCallsDiscarding`, `ClosableJournal`)이 정합니다. 따로 읽던 함수 `is_blocking`·`is_volatile`·`declares_durability`·`is_process_local`·`declares_process_locality`·`declares_dispatch_limit`·`owner_pid_of`·`batch_writer`·`dispatch_limit_of`·`settlement_check`·`discard_settled_calls`는 없앴습니다.
- 검증기·서명 검증기·주체 디렉터리·상태 로그·감사 싱크의 선택 멤버(`method`, `independent_of_generator`, `uses_evidence`, `symmetric`, `key_state`, `tenant_scoped`, `permissions_for`, `anchored`, `add_execution_guard`)도 선언했는데 형식이 틀리면 `DeclarationError`(`tystio.agent.kernel.checks`, `TypeError`이자 `ValueError`)입니다. 전에는 `symmetric = 0`이나 `method = "deterministic"`을 조용히 기본값으로 읽었습니다. `None`은 선언하지 않은 것으로 봅니다.
- `VerificationCalls`에 `principal`이 필수 멤버로 들어갔습니다. 검증기에 넘기는 호출 객체는 실행 주체를 가집니다. `HumanReviewVerifier`는 이 값으로 요청자를 대조하고, 없을 때 내던 `human_review_principal_missing`은 없앴습니다.
- `tystio.agent.sdk.errors`의 확실성은 `EffectCertainty` 값입니다. `EffectError.certainty`와 `EffectIdConflict(certainty=)`는 `EffectCertainty`를 쓰고, 문자열 상수 `CONFIRMED`·`NOT_EXECUTED`·`IN_PROGRESS`·`FAILED`·`UNKNOWN`과 `certainty_of_error`를 없앴습니다. 상태에서 확실성을 읽는 함수는 `recorded_certainty`입니다. `EffectCertainty`는 `StrEnum`이라 `"confirmed"`와의 비교는 그대로 맞습니다.
- 직접 만든 효과 저널은 `durable = True` 또는 `False`를 선언해야 합니다. 선언하지 않은 저널은 런타임을 만들 때 `SecurityConfigurationError`(`effect_journal: ... must declare durable`)입니다. 전에는 선언이 없으면 재시작해도 남는 저널로 보았습니다. 
- 동기 복구 API를 없앴습니다. `ManagedEffect.recover`는 `await ManagedEffect.arecover()`(또는 `await runtime.recover_effects()`), `JournaledBackend.recover_interrupted`는 `await JournaledBackend.arecover_interrupted()`로 바꿉니다. 동기 경로가 비동기 감사 싱크를 거부할 때 쓰던 `AuditAsyncRequired`(`tystio.agent.sdk`)와 `AsyncHookRefused`(`tystio.agent.core.effects.errors`)도 없앴습니다. `AuditEmitter`는 동기 `emit`·`authorization_guard`·`approval_consumed`·`effect_transitioned` 없이 `aemit`과 `a`로 시작하는 훅만 가지며, 동기 싱크에도 같은 훅을 씁니다.
- `allow_volatile_effect_journal`은 SECURE에서만 필요합니다. `SecurityConfig.development()`는 이 값을 켜지 않고, DEVELOPMENT는 메모리 저널을 면제 없이 받습니다. 면제를 켠 채 영속 저널을 넘기면 어느 자세에서든 `allow_volatile_effect_journal: contradicts the durable journal`입니다. `ClosedEffectJournal`은 `durable = False`를 선언합니다.
- `App.development()`의 `TYSTIO_ENV=production` 거부와 `App.secure()`의 메모리 저널 거부는 SDK 검사(`validate_settings`)가 냅니다. 예외는 `PostureRefused`가 아니라 `SecurityConfigurationError`이고 메시지는 `Runtime`과 같습니다. `validate_settings`는 키워드 전용 `journal=`을 받아 저널 검사도 앱 생성 시점에 합니다.
- `tystio.agent.core.effects.effect_ids_for`를 없앴습니다. 실행이 이름별 effect id 순서를 직접 가지며 `ctx.effect_ids(label)`로 받습니다. `MediatedContext`를 직접 구현한 컨텍스트는 `effect_ids(label) -> EffectIds`를 더해야 합니다. 전에는 모듈 전역 표가 컨텍스트 속성을 getattr로 읽어 순서를 찾았습니다.
- `AuditEmitter.asynchronous`를 없앴습니다. 싱크 종류에 따라 갈리는 경로가 남아 있지 않습니다. 실행 종료 기록은 싱크와 관계없이 취소되어도 끝까지 쓴 뒤 취소를 전달합니다(전에는 비동기 싱크만).
- `AuditEmitter.set_policy_version`은 변경을 대기열에 넣기만 합니다. 동기 싱크도 `policy.changed`를 바로 쓰지 않고 다음 이벤트나 `aclose`에서 순서대로 씁니다.
- 표준 블록 검증기는 읽어야 할 필드가 없거나 대상이 객체가 아니면 모두 `fail`(`field_missing`)을 냅니다. 전에는 `GroundingVerifier`, `GuardrailVerifier`, `PiiVerifier`, `ComplianceVerifier`, `InjectionVerifier`가 `unknown`을 냈고 나머지는 `fail`이었습니다. 필드가 빠진 후보는 판단할 수 없는 것이 아니라 틀린 후보이므로, 수정 가능 차원이면 `revise`, 아니면 `block`이 됩니다.
- `retry_safe_of_error`의 `context=`는 `effects_reached=`(이 실행이 도달한 effect id 집합)로 바뀌었습니다. 컨텍스트 속성을 이름으로 찾지 않습니다.
- 도구에 `key=`를 주면 `key_scope='global'`(실행을 넘어 키 값마다 효과 하나) 또는 `'run'`(한 실행 안에서 키 값마다 효과 하나)을 함께 적어야 합니다. 빠지면 등록할 때 `SdkError`입니다. 전에는 기본이 `'run'`이라 웹 요청마다 새 실행이 되는 앱에서 같은 키의 재시도가 다시 실행됐습니다. 0.3 동작을 유지하려면 `key_scope='run'`을 적습니다.
- `App`에 등록하는 에이전트의 인자 이름으로 `run_id`와 `principal`을 쓸 수 없습니다. `App.run`·`App.arun`이 실행 자체를 위해 쓰는 이름이라, 등록할 때 `SdkError`입니다. 전에는 값이 실행 id로 들어가고 에이전트에는 인자가 빠졌습니다.
- SECURE 런타임(`App.secure` 포함)은 `require_released_returns`가 기본으로 켜져 있습니다. 에이전트는 `ctx.release`가 돌려준 `ReleaseResult`, `None`, 또는 그것만 담은 list·tuple·dict를 반환해야 하고, 다른 값은 `UnreleasedReturn`입니다. 끄려면 `require_released_returns=False`(App은 `runtime_options`)를 적습니다. DEVELOPMENT 기본은 그대로 꺼져 있습니다.
- `require_released_returns`는 `requires`를 선언하지 않은 에이전트에도 적용됩니다. 그런 에이전트는 같은 실행이 판정한 결과(예: 하위 에이전트의 `ReleaseResult`)를 그대로 넘길 수 있습니다. 전에는 `requires`가 없는 에이전트의 반환을 검사하지 않았습니다.
- 등록된 도구는 모든 경로에서 선언된 키로 효과 id를 정합니다. `await tool(ctx, *args)`처럼 직접 부르면 `key=`와 `key_scope`가 정한 id로 실행되고, 첫 위치 인자를 효과 id로 받지 않습니다. 전에는 직접 호출만 `tool(ctx, "id", ...)`처럼 id를 첫 인자로 받아 같은 도구가 경로에 따라 다른 id를 썼습니다. id를 직접 정하려면 `ctx.tool(tool, ..., effect_id=)`, `tool.dispatch(ctx, args, kwargs, effect_id=)`, `ctx.call(..., effect_id=)` 중 하나로 덮어씁니다.
- `ctx.call(resource, action, arguments)`는 `effect_id`가 없으면 그 경로에 등록된 도구의 선언된 키를 씁니다. `blocks.tool.dispatch`와 `recipes.run_tool`도 등록된 도구에 `effect_id`를 요구하지 않으며, 주어진 값은 비어 있지 않은 문자열이어야 합니다. 브리지의 `mediated_function`도 선언된 키로 실행합니다.
- 보안 보고서에 `released_returns` 보호 항목이 생겼습니다. `require_released_returns`가 켜져 있으면 `active`, 꺼져 있으면 `disabled`입니다. 그래서 `require_released_returns=False`로 연 SECURE 런타임은 `weakened`이고, `require_secure_posture`, `tystio-agent check --posture secure`, `require_secure=True`인 백엔드가 거부합니다.
- `Runtime`의 생성자는 내부용입니다. `Runtime.local`이 조립한 `RuntimeParts` 하나를 위치 전용 인자 `_parts`로 받습니다. 전에는 kernel, tracker, issuer 같은 내부 부품 25개를 키워드 인자로 받았습니다. 런타임은 `Runtime.local`이나 `Runtime.development`(또는 `App`)로 만듭니다.
- `PermissionRule`의 `delegation_proofs`, `ReceiptIssuer`의 `ttl`·`policy_version`·`qualified`, `TraceExchange.record_exchange`의 `failure`는 키워드 전용입니다. 코어 함수 전체가 위치 인자 4개 이하, bool 위치 인자 없음 규칙을 지키고, 이를 위해 내부 함수(블록 서비스, 분석기, 감사 span, 백엔드)의 뒤쪽 인자도 키워드 전용이 되었습니다.
- 내부 함수 `require_part`의 `what`, `run_parallel`의 `limit`, `Runtime.release_state`의 `agent_node_id`, `Runtime.issue_receipt`의 `run_id`는 키워드 전용입니다.
- 0.3 개발 중 팩마다 나눴던 `motif-pack-*` 배포본은 없어졌습니다(PyPI에는 올린 적이 없습니다). 모든 팩은 코어와 같은 버전으로 함께 내는 배포본 `tystio-packs` 하나에 들어 있고, `tystio-packs`는 같은 버전의 `tystio-agent`를 요구합니다(ADR 0009). `tystio-agent[ko]`, `tystio-agent[pdf]`, `tystio-agent[all]` 같은 extra는 그대로이며, `tystio-packs`와 그 팩에 필요한 서드파티 의존성을 설치합니다(`pdf`는 `pypdf[crypto]`, `integration` 팩은 `httpx2`, 나머지는 없음). 코어만 설치하면 팩은 없습니다. `tystio-packs`가 설치되면 모든 팩이 `tystio-agent pack list`에 나오고, `pypdf` 없이 `tystio.packs.pdf`를 import하면 `pip install 'tystio-agent[pdf]'`를, `httpx2` 없이 `dart`·`ecos`·`kosis`·`business` 팩의 도구를 불러오면 그 팩의 extra를 안내하는 `ModuleNotFoundError`가 납니다.
- `zh`·`en`의 `period.parse`는 어림 표현(`约一年`, `about 3 days`)을 `ValueError`로 거부합니다. 전에는 정확한 기간으로 돌려줬습니다(`ko`는 이미 거부).
- `ko.date.resolve`는 여러 단위가 이어진 상대 날짜(`1년 2개월 후`), `다음 다음 주`, `전후`에 `None`을 돌려줍니다. 전에는 마지막 부분만 읽어 틀린 날짜를 냈습니다.
- `ko`·`zh` 숫자 읽기에서 큰 단위 앞의 0은 0입니다(`0만` → 0, `0억 5천만` → 50,000,000). 전에는 1로 읽었습니다. `zh`는 큰 단위 뒤에 수 없이 오는 작은 단위(`一亿万`)를 거부합니다.
- `hwpx.table.extract`는 본문의 표만 돌려줍니다. 머리말·각주·글상자 안의 표는 `text.extract`와 같이 읽지 않습니다.
- `hwpx.text.extract`와 `HwpxParser`는 표를 `table.extract`와 같은 격자로 씁니다. 병합된 셀이 덮은 열은 빈 칸이 되어(`rowSpan=2`인 `A` 옆 행은 `\tC`) 열이 어긋나지 않습니다. 변경 추적으로 삭제 표시한 텍스트(`hp:deleteBegin`–`hp:deleteEnd` 사이)는 읽지 않고, 삽입 표시한 텍스트는 그대로 읽습니다.
- SQL 정책은 토큰 사이에 공백·탭·줄바꿈 외의 문자(U+00A0, U+3000 등)가 있으면 `not_parsable`, T-SQL 잠금 힌트(`WITH (TABLOCKX)` 등)는 `not_a_select`로 거부하고, `##이름`을 허용된 표로 보지 않습니다. `ORDER BY`의 별칭 예외는 따옴표와 대소문자까지 같은 이름에만 적용합니다.
- `calculate.evaluate`는 28자리로 반올림해야 하는 덧셈·곱셈을 `CalculationInvalid`로 거부합니다(나눗셈과 거듭제곱은 전처럼 반올림). 변수와 리터럴은 자릿수를 그대로 둡니다.
- `ParsedDate`는 `datetime`을 받지 않습니다.
- MCP 도구 스키마에 자기 문서 밖을 가리키는 `$ref`·`$dynamicRef`가 있으면 불러올 때 `ValueError`입니다.
- `PolicyHolder.revoke`는 로그에 적을 수 없는 인자에 `ValueError`를 내고, `ExternalRunId`는 문자열이 아닌 id를 만들 때 거부합니다.
- 브리지 요청 토큰은 중재되는 요청 본문·저널·녹화에 들어가지 않습니다. 이 변경 전에 녹화한 HTTP provider 호출은 다이제스트가 달라 다시 녹화해야 합니다.
- 녹화 파일 이름에 무작위 토큰이 붙습니다(`<번호>-<다이제스트>-<토큰>.recording.json`).
- `tystio-agent run`은 결과에 NaN·Infinity가 있으면 종료 코드 1입니다(`--json`은 오류 응답을 씁니다). `dev --port`가 범위를 벗어나면 사용법 오류(2)입니다.
- `Runtime.released`는 감사 싱크와 저널을 닫은 뒤에만 `True`입니다.
- 에이전트·블록에 붙인 `@register(resource, action)`은 도구 호출과 같은 권한 규칙을 거칩니다. 정책 홀더가 있으면 요청자·행위자·서비스가 principal의 테넌트에서 그 권한을 가져야 하고, 아니면 `permission_denied`입니다. 전에는 정책 허용 목록만 봤습니다.
- `STATE_WRITE`도 공개 검사 대상입니다. 목적지를 선언한 앱에서 상태 쓰기 대상이 선언된 목적지가 아니면 `unknown_destination`, 실행의 레이블이 목적지 등급을 넘으면 `label_exceeds_destination_clearance`입니다. 상태 쓰기 리소스마다 `Destination`을 더해야 합니다. SECURE는 `STATE_WRITE` 경로에 소스 레이블을 요구하지 않습니다.
- 소유자 전용 파일(감사 로그, span 파일, 아웃박스, 저널, 원장, 상태 로그, 앵커, 녹화)은 심볼릭 링크를 따라가지 않고, 일반 파일이며 호출자 소유이고 하드 링크가 하나일 때만 씁니다. 로그 경로를 링크로 두었거나 파일 소유자와 다른 uid로 쓰는 배치는 닫힌 쪽으로 실패합니다.
- 체인 로그는 다른 내용이 든 파일을 덮어쓰지 않고 손상으로 거부합니다. `JsonRecordStore`와 `FileRecordVault`는 디렉터리와 없는 상위 디렉터리를 0700으로 만듭니다.
- `FileHeadAnchor`는 32바이트보다 짧은 키를 `ValueError`로 거부합니다.
- 중재되는 요청은 검사한 그대로 다시 만들어 보냅니다. 호출자가 넣은 `Host` 헤더는 쓰지 않고, `timeout` 외의 요청 확장은 버리며, 메서드를 바꾸는 헤더(`X-HTTP-Method-Override`, `X-HTTP-Method`, `X-Method-Override`)는 `RequestRefused`입니다.
- 중재된 응답이 32 MiB를 넘으면 `ResponseTooLarge`입니다(`MediatedHttp(max_bytes=...)`로 바꿉니다).
- SQL 정책은 32,768자를 넘는 SQL을 `sql_too_long`으로 거부합니다.
- `hwpx`는 속성이 100만 개를 넘는 문서를 거부합니다.
- `answer`, `generate`, `output.generate`는 모델을 키워드 인자 `model=`로 받습니다: `answer(ctx, question, documents, model=llm)`, `generate(ctx, prompt, input, model=llm)`, `output.generate(ctx, input, parse, model=llm)`. `generate`의 지시문은 여전히 필수 위치 인자입니다.
- `rerank`, `document.parse`, `GroundingVerifier`, `ModelCheck`의 `prompt`는 키워드 전용 `prompt: str | None = None`이고, `None`이나 빈 문자열은 블록 기본 지시문입니다. 블록 기본 지시문은 각 블록 패키지의 `*_PROMPT` 상수로 공개하며, `answer`·`rerank`·`document`의 `DEFAULT_PROMPT`는 `ANSWER_PROMPT`·`RERANK_PROMPT`·`PARSE_PROMPT`가 되었습니다. `rerank`와 `document.parse`에 `attempts=1`을 더했습니다.
- `tool.dispatch`와 `tool_execution.run_tool`의 `effect_id`는 `None`이 기본값입니다. 등록된 도구에는 필요하고, 블록이나 에이전트에 넘기면 `ValueError`입니다. `context.pack`의 `budget` 오류 메시지는 `budget: must be at least 1`입니다.
- `Kernel`, `LabelTracker`, `LabelAuthority`, `ReceiptAuthority`의 `open_runs`가 필수 키워드 인자입니다. 생략하면 따로 만든 `OpenRuns`를 쓰던 동작이 없어졌습니다.
- `bridge.http.client`는 실행의 `ctx`가 아닌 객체(런타임이나 실행 수명 정보가 없는 객체)를 `SdkError`로 거부합니다. 전에는 실행이 아직 열려 있는지 확인하지 않고 클라이언트를 만들었습니다.
- `MediatedBoto`는 허용한 업스트림 출처로만 요청을 보냅니다. `origins=`를 주지 않으면 클라이언트 리전과 파티션의 `bedrock-runtime`·`bedrock-runtime-fips` 엔드포인트만 허용하고, 리전이 없거나 모르는 파티션이면 `ValueError`입니다. `endpoint_url`로 바꾼 VPC 엔드포인트 등은 `origins=`로 넘깁니다. 응답 본문이 32 MiB를 넘으면 `ResponseTooLarge`입니다(`max_bytes=`). `transport`·`proxy`와 같은 예외입니다.
- Bedrock 요청 본문의 `anthropic_beta`(Converse는 `additionalModelRequestFields.anthropic_beta`)를 베타로 읽어 규칙 세트의 베타 허용 목록을 적용합니다. 문자열 목록이 아니면 `RequestRefused`입니다.
- `Endpoint`의 `body_keys`에 `tools`가 있고 `tools` 규칙이 없으면 클라이언트 도구만 받고 서버 도구는 모두 거부합니다. 중재 도구 결과에 NaN·Infinity가 있으면 `ValueError`입니다.
- `OtelBridge`는 기본으로 인자·반환값·호출 본문을 기록하지 않습니다(`capture_bodies=False`). 값 수집을 켜도 자격 증명으로 보이는 이름 아래의 값은 중첩된 객체·목록까지 `[withheld]`로 가리고, 그다음에 `redact=`를 적용합니다.
- 가릴 이름은 구분자와 camelCase 경계에서 낱말로 나눠 소문자로 보고, 낱말이 `auth`·`authorization`·`signature`·`sig`이거나 `key`·`token`·`secret`·`password`·`passwd`·`credential`·`session`·`cookie`로 끝나면 가립니다(`apiKey`, `X-Api-Key`, `session_id`는 가리고 `max_tokens`, `author`는 그대로). 녹화된 요청에도 같은 규칙을 씁니다.
- `Recorder`는 `redact=` 없이 실패한 호출의 예외 타입 이름만 녹화합니다. 전에는 예외 메시지를 그대로 남겼습니다.
- `read_audit_log`는 심볼릭 링크를 따라가지 않고 일반 파일만 읽으며, `max_bytes`(기본 256 MiB)를 넘는 로그는 `AuditUnavailable`입니다.
- `facts_of`는 코드 객체의 첫 줄로 에이전트 정의를 찾고, 찾지 못하면 `AnalysisError`입니다. `facts_from_source`는 `first_line` 없이 같은 이름이 여러 번 정의되면 `AnalysisError`입니다.
- MCP 도구 스키마에 JSON이 아닌 값(객체, NaN 등)이 있으면 불러올 때 `ValueError`이고, `refresh`는 그런 스키마로 바뀐 도구를 막습니다.
- `ext.storage.chainlog.ChainPolicy`는 `ChainSpec(module, subject, body_fields, errors, policy)`가 되었고, 앵커 정책 세 값은 `ChainLogPolicy`로 묶였습니다. `FileStateLog`의 앵커 오류는 계속 `StateLogCorrupt`이지만 잘림·불일치·초과·앵커 없음·인증 안 된 기록마다 다른 메시지를 냅니다.
- 인용 검사(`answer` 블록, `CitationVerifier`)는 단어나 숫자를 중간에서 자른 인용을 `quote_mismatch`로 거부합니다(`1500`에서 자른 `150`, `refundable`에서 자른 `refund`). 라틴·그리스·키릴 문자와 숫자 경계가 대상이고 한글·한자·가나 경계는 전처럼 받습니다. 비교 전에 전각 ASCII와 전각 공백, 둥근 따옴표, `…`를 접습니다(NFKC는 쓰지 않습니다).
- `pii`의 기본 카드 번호 패턴은 공백·하이픈·점으로 묶은 4-4-4-4, 4-4-4-4-3, 4-6-4, 4-6-5 형식을 가리고, 구분자 없는 13–19자리는 Luhn 검사를 통과할 때만 가립니다. 전에는 구분자 없는 15–16자리를 검사 없이 가렸습니다. `PiiVerifier`도 같은 기준입니다.
- `pii.mask`·`pii.detect`·`PiiVerifier`·`extract`·`classify`(`batch.classify` 포함)·`normalize`는 1,000,000자(`MAX_TEXT_CHARS`)를 넘는 텍스트를 `ValueError`로 거부합니다.
- 이름이나 패턴의 목록을 받는 곳은 문자열 하나를 `ValueError`(`must be a sequence of strings, not one string`)로 거부합니다: `PiiVerifier`·`ComplianceVerifier`·`InjectionVerifier`·`ReconciliationVerifier`의 `fields`, `AllowedLabelVerifier`의 `labels`, `state.track`의 `known`·`clear`, `route`의 `destinations`, `pii`·`extract`·`classify`·`batch.classify`·`extract.library`의 패턴표 값. 전에는 문자열을 글자 단위로 쪼개서 `pii.mask(patterns={"name": "Kim"})`이 `K`·`i`·`m` 세 패턴으로 글자 `i`까지 가렸습니다. 네 벌이던 패턴표 검사를 하나로 모아 메시지가 `<모듈>: patterns.<이름>: rule N is not a valid regular expression`처럼 바뀌었습니다.
- `answer`, `batch.classify`, `generate`, `date.resolve`, `entity.link`, `retrieve`, `chunk`에 입력 상한을 두었습니다. 텍스트 인자(`question`, `prompt`, `expression`, `mention`, `query`)는 1,000,000자, `answer`의 문서는 10,000개와 텍스트 합계 1,000,000자, `batch.classify`의 입력은 10,000개와 입력 하나의 JSON 1,000,000자, `generate`의 `input`은 JSON 1,000,000자와 `maximum_length` 1,000,000 이하, `retrieve`의 `limit`은 10,000 이하, `chunk`는 문서 10,000,000자와 조각 100,000개까지입니다. 넘으면 `ValueError`입니다.
- `reconcile`과 `ReconciliationVerifier`의 `tolerance`는 `float`을 거부하고 `Decimal`·`int`·숫자 문자열만 받습니다. 허용 오차 비교는 수의 크기와 관계없이 정확합니다. 전에는 28자리를 넘는 차이를 반올림해 비교했고, `9.99e999999`와 `-9.99e999999`처럼 차이가 표현 범위를 넘으면 `Overflow`가 블록 밖으로 나왔습니다. 정확한 수 읽기는 `calculate`와 같은 구현 하나를 씁니다.
- `extract`는 모델이 위치 없이 답한 텍스트가 원문에 여러 번 나오는데 그 언급이 남은 자리보다 적으면 `ExtractionInvalid`(`occurs N times; give start and end for each mention`)로 거부하고, `attempts`가 남았으면 다시 묻습니다. 전에는 앞쪽 자리로 추측했습니다.
- `CitationVerifier`와 `SpanInSourceVerifier`는 `evidence_id`가 없거나 문자열·정수가 아니면 어떤 문서와도 맞추지 않습니다(`evidence_not_found`, 상세 `no evidence id`). 전에는 없는 id가 문자열 `"None"`이 되어 id가 `"None"`인 문서와 맞았습니다.
- SQL 정책은 4,300자리를 넘는 `LIMIT`을 `limit_missing_or_too_large`로 판정합니다. 전에는 정수 변환의 `ValueError`가 잡히지 않아 검증기가 멈췄습니다. 여러 표를 조인한 질의의 열 검사는 선형 시간입니다. 전에는 열마다 조인 전체를 다시 훑어 16k자 질의에 6초 가까이 걸렸습니다.
- `date.rules`, `guardrail.checks`, `normalize.steps` 설정을 거부하는 메시지에 대상 이름이 들어갑니다(`<모듈>: rules: ...`).
- SQL 정책은 따옴표로 감싼 표·열·한정자·별칭 이름을 대소문자까지 그대로 허용 목록과 비교합니다(`users`가 허용이면 `"Users"`는 `table_not_allowed`).
- `exact_json`은 UTF-8 JSON이 아닌 내용을 `UnverifiableValue`로 거부하고, `json_copy`는 문자열이 아닌 dict 키와 256단 넘는 중첩을 `UnverifiableValue`로 거부합니다. `json_value`는 `Decimal`을 고정소수점 문자열로 씁니다(`0E-8` → `0.00000000`, 지수가 1000을 넘으면 전처럼 지수 표기).
- `hybrid_search`는 `ResponseInvalid`이거나 `tystio.agent` 밖에서 정의된 예외만 실패한 소스로 세고, `RUNTIME_FAILURES`를 없앴습니다. weakref를 걸 수 없는 저널은 `ManagedEffect`와 `serial_thread_for`에서 `TypeError`입니다.
- `PolicyHolder.add_validator`는 효력이 있는 현재 번들을 먼저 검사하고, 통과하지 못하면 `BundleRejected(invalid_policy)`를 내며 검사기를 등록하지 않습니다.
- `contracts.number.convert`는 ASCII 숫자만 받습니다. 값 계약의 개수 검사 메시지는 "must be at least N"입니다. `InMemoryJournal(max_settled=)`, `ApprovalLedger(max_live_requests=)`, `SerialThread(idle_seconds=)`는 bool·소수·NaN을 거부합니다.
- `ko`·`zh` 숫자 읽기는 단위 뒤에 그 단위의 자리에 들어가지 않는 수가 오면 거부합니다(`1천1500`, `1만20000`, `십12`, `1万20000`). 소수로 센 단위 뒤에는 마지막 자릿수보다 작은 자리만 남습니다(`1.5만500`은 15500, `1.5만5천`은 거부).
- `ko`·`en`·`zh`의 `quantity.parse`는 `mg`·`mm`·`ml`의 `m`을 대문자로 쓰면 거부합니다(`5Mm`, `5MG`, `500ML`). `M`은 메가입니다.
- `dart`의 `filing.parse`·`statement.parse`는 형식이 틀린 응답 필드를 `ResponseError`(status `invalid`)로 냅니다. 없거나 빈 필드는 `""` 대신 `None`입니다.
- 옮긴 코드가 내는 오류 메시지와 로거 이름의 경로가 새 모듈을 가리킵니다(예: `core/effects/memory.py: effect: ...`, `sdk/execution/runs.py: run: ...`).
- `RecentDigests`와 `RecentResults`를 `Recent`로 합쳤습니다. 기본은 값 자체로, `Recent(key=id)`는 객체 동일성으로 찾고, 최근 1024개를 넘으면 가장 오래된 것부터 잊습니다. `limit` 인자는 없어졌습니다.
- `Kernel.start`를 없앴습니다. `execute`나 `start_awaiting_guards`를 쓰세요.
- `JournalWrite.begins`, `InMemoryRunStore.raw`, `SerialThread`의 `name` 인자를 없앴습니다.
- `tystio.agent.core.mediation.principal`이 `require_replay_limits`를 내보내지 않습니다.
- `tystio.agent.ext.integrations.providers.contract` 모듈을 없앴습니다. `ModelRequestLike`·`Completion`·`ModelRefused`는 `tystio.agent.ext.integrations.providers.openai`에 있고, 나머지 도우미는 공개하지 않습니다.
- dart `FilingPage.to_dict`를 없앴습니다. `json_value(page)`는 전과 같은 객체를 돌려줍니다.
- `CredentialTransport`(와 dart 팩의 `KeyTransport`)는 `upstream=`으로 받은 전송을 `aclose()`에서 닫지 않습니다. `MediatedHttp`처럼 직접 만든 기본 전송만 한 번 닫습니다. 기본 전송은 첫 요청 때가 아니라 만들 때 생깁니다.
- 개발 도구의 슬롯 검사(`check_candidate`, 매니페스트의 `snippet`)는 그대로 붙여 쓸 수 없는 후보에 스니펫을 내지 않습니다(`None`): `functools.partial`, 바운드 메서드, 인자 없이 만들 수 없는 클래스와 그 인스턴스. 전에는 `partial()` 같은 코드를 냈습니다.
- `generate`의 `maximum_length`는 bool·소수·문자열을 `maximum_length: must be at least 1`로 거부합니다. 전에는 `True`를 1로 받고 `2.0`을 스키마에 그대로 넣었습니다.
- 녹화의 `occurrence` 검사는 새 녹화와 저장된 녹화에서 같은 메시지(`occurrence: must be at least 0`)를 냅니다.
- `Runtime.local`(그리고 `development`, `OutputGate`, 앱)은 프로필을 검사기마다 한 번만 적용합니다. 전에는 런타임이 쓰는 검사기에 프로필이 두 번 적용되어 `runtime.components`·영수증 권한이 가진 검사기와 달랐습니다.
- 저널은 이미 기록이 있는 효과 id의 `begin`을 `EffectAlreadyRecorded`(`IllegalTransition`의 하위 클래스, `tystio.agent.kernel.effects.errors`)로 거부합니다. 직접 만든 저널도 이 예외를 내야 합니다. 등록된 도구는 이 예외와 `EffectRecordExists`만 `EffectIdConflict`로 바꾸며, 메시지에 "already has a record"가 든 다른 `IllegalTransition`은 그대로 올라갑니다. `ManagedEffect`도 의도 기록 중 이 예외만 같은 id의 다음 세대로 넘기는 근거로 봅니다.
- `ToolOutcomeUnconfirmed`는 `tystio.agent.sdk.errors`(그리고 `tystio.agent.sdk`)의 클래스 하나뿐이며 `EffectError`입니다. `core.effects.errors`·`core.effects`와 `sdk.agents.decorators`에서는 사라졌고, 만들 때 `module=`이 필요합니다. LangChain 도구가 내는 확인되지 않은 결과를 `tool_execution.run_tool`이 이제 `unconfirmed`로 보고합니다(전에는 예외가 빠져나갔습니다).
- `sdk.agents.tool_keys.UNKEYED_SCOPES`와 `app.registry.KEYED_SCOPES`를 `tool_keys.KEYLESS_SCOPES` 하나로 합쳤습니다.
- `FileEffectJournal(max_batch=)`와 아웃박스의 `max_pending_bytes`·`batch_size`·`rotate_bytes`·`max_read_bytes`는 bool·소수를 거부합니다. `FileEffectJournal`의 메시지는 `max_batch: must be at least 1`입니다.
- `McpConnection`은 거부한 인자를 밝힙니다: `connect_timeout_seconds: must be positive`, `reconnect_delay_seconds: must be at least 0`.
- `en.number.extract`는 숫자에 붙은 `k`·`M`·`mn`·`bn`·`tn`을 통화 기호가 없어도 곱합니다(`5k units` → 5000, `10M people` → 10,000,000). 전에는 `5k`를 어림 5로, `10M`을 정확한 10으로 읽었습니다. 통화 기호 없이 숫자에 붙은 소문자 `m`(`5m tall`)은 미터인지 백만인지 알 수 없어 숫자로 내지 않습니다. `en.number.parse`도 같은 규칙으로 앞의 통화 기호와 붙은 접미사를 읽고(`2k` → 2000, `$1.5m` → 1,500,000), 통화 기호 없는 `5m`은 `may be metres or million` `ValueError`로 거부합니다.
- `us.routing.validate`는 접두 `00`(`000000000` 포함)을 거부합니다. 유효한 접두는 01–12, 21–32, 61–72, 80입니다.
- 인용 검사(`answer` 블록, `CitationVerifier`)는 두 숫자 사이의 `.`·`,`·`'`·U+066B·U+066C와 숫자 앞의 부호(`-`·`+`·`−`)를 숫자의 일부로 봅니다. `1.5`에서 자른 `5 million`, `1,500`에서 자른 `500 USD`, `-30`에서 자른 `30`처럼 숫자 중간에서 시작하거나 끝나는 인용은 `quote_mismatch`입니다. `10-30`처럼 숫자나 글자 뒤의 하이픈은 부호로 보지 않습니다.
- `output.generate`는 파서가 거부한 응답만 다시 시도합니다. 모델 호출 자체가 낸 `KeyError`·`ValueError`·`TypeError`는 첫 시도에서 그대로 올라갑니다. 전에는 `attempts`만큼 다시 부른 뒤 `StructuredOutputInvalid`("rejected by the parser")로 바꿨습니다. 블록이 함께 쓰는 재시도 도우미도 거부 예외를 응답을 읽는 단계에서만 잡습니다.
- `hybrid_search`는 어떤 소스에 묻기 전에 인자를 모두 검사합니다(`minimum_score`, `weights`의 값, `candidates`의 타입, `reranker`의 타입, 재순위 모델이 있으면 질의 길이). 전에는 `minimum_score="0.5"`가 모든 소스의 `TypeError`가 되어 `SearchFailed`로 나왔습니다. 재순위 모델이 받을 수 없는 후보(본문 32,768자 초과, 식별자 256자 초과)는 재순위 모델 실패로 남기지 않고 부르기 전에 `ValueError`를 냅니다.
- `chunk`는 문자 클러스터 안에서 자르지 않습니다. 결합 문자, ZWJ 이모지 묶음, 이체 선택자, 피부색 수식자, 국기 한 쌍, 풀어 쓴 한글의 중성·종성, 태국어 모음을 앞 글자와 함께 두고, 클러스터 하나가 `size`보다 길 때만 자릅니다. `。`·`！`·`？`·`．`는 뒤에 공백이 없어도 문장 끝입니다.
- `tystio-agent`에 필수 의존성이 없습니다. `tystio-viewer`는 새 extra `viewer`로 옮겼습니다(`pip install 'tystio-agent[viewer]'`, `all`에는 들지 않음). 런타임과 `tystio.agent.app` import는 viewer를 불러오지 않고, `--app`을 받는 명령(`run`·`check`·`manifest`·`dev`)과 정적 분석(`ext.analysis`)처럼 viewer가 필요한 곳은 설치할 extra를 알려 주는 오류를 냅니다.
- `tystio/agent/_surface.py`가 공개 계층을 정합니다. Public(애플리케이션이 import하는 모듈)과 Extension(바깥 저널·싱크·디렉터리·검증기·전송이 구현하는 프로토콜)이 아닌 모듈은 Internal입니다. 공개 API 스냅샷(`tests/project/public_surface.json`)은 Public·Extension 모듈만 고정합니다(186개 중 104개). 팩은 `contracts`·`sdk`·`blocks`·`bridge`를 Public·Extension 모듈로만 import하므로 `from tystio.agent.sdk.execution.runtime import Runtime` 같은 import는 `check_boundary`에서 실패합니다.
- `JournaledBackend`는 Public입니다. `ExperimentalWarning`과 `allow_experimental`을 없앴고 `TYSTIO_ENV=production`에서도 그대로 시작합니다. 실행 기록을 파일에 두는 `FileRunStore`(`tystio.agent.app`, `tystio.agent.ext.storage.runs`)를 더했습니다. 실행 하나가 소유자 전용 JSON 파일 하나이고, 저장할 때마다 내용 다이제스트와 함께 통째로 바꾼 뒤 fsync하며, 고쳐진 파일이나 다른 실행의 파일은 `RecordCorrupt`입니다. `RunRecord`에 `to_dict`·`from_dict`가 생겼습니다. `FileRunStore.running()`은 믿을 수 없는 기록을 하나에서 멈추지 않고 모두 모아 `RecordCorrupt` 하나로 알립니다. API 안정성 문서의 Experimental 등급도 없앴습니다.
- 보안 태세(SECURE) 앱의 실행 요약은 공개한 값을 출력하지 않고 결정과 값의 타입만 적습니다.
- `run_tool`은 출력 검사가 결과를 보류하면 `ToolRun.result`를 `None`으로 둡니다. 전에는 보류된 결과도 원래 값을 돌려줬습니다. 도구가 실행된 뒤 출력 검사가 예외를 내면 예외 대신 `outcome="withheld"`와 `check_failed` 판정을 돌려줍니다. 입력 검사가 실패하면 전처럼 도구를 실행하기 전에 예외가 납니다.
- 프로필의 `guardrail.baseline`은 커널에서 강제됩니다. 결정적 검사(`PatternCheck`, `LengthCheck`, `deterministic = True`를 선언한 검사)는 `tool.dispatch`나 등록된 도구를 직접 부르는 경로에서도 도구 호출을 `guardrail_refused:<check_id>`로 거부합니다. 전에는 `guardrail()`과 `run_tool()` 안에서만 돌았습니다. `ModelCheck`는 전처럼 `guardrail()`과 `run_tool()`에서만 돕니다.
- `GuardrailVerifier`의 block 판정은 `revisable=False`인 영수증을 냅니다. 이런 영수증이 있는 차원은 정책이 수정 가능으로 두어도 릴리스에서 REVISE가 아니라 BLOCK입니다.
- 한 실행이나 에이전트 호출이 `ctx.release`로 판정한 서로 다른 결과가 `RuntimeLimits.max_release_records`(기본 65,536)에 이르면 다음 `ctx.release`는 판정하기 전에 `ReleaseHistoryFull`을 냅니다. 전에는 1,024개를 넘으면 오래된 판정을 조용히 잊어, 첫 결과를 돌려주는 에이전트를 `require_released_returns`와 백엔드가 거부했습니다. 같은 결과를 다시 공개하면 새로 세지 않습니다.
- `require_released_returns`는 키가 문자열이 아닌 dict를 `UnreleasedReturn`으로 거부합니다. dict의 키는 호출자의 필드 이름으로 보고 검증하지 않으므로, 검증되지 않은 데이터를 키에 담지 마세요.
- `tystio-agent run --json`은 `--agent`·`--input`을 사용법 오류(종료 코드 2)로 거부합니다. 전에는 말없이 무시했습니다.
- `xlsx`에서 기준 셀이 없는 공유 수식 셀의 수식은 `None`이 아니라 `#REF!`입니다.
- `Recorder`는 호출 뒤의 녹화 실패를 예외로 올리지 않고 `Recorder.unrecorded`에 남기고 경고 로그를 씁니다. 녹화할 자리는 호출 전에 `reserve`로 확보하고, 자리가 없으면 호출하지 않고 `VaultCapacityExceeded`입니다.
- `Runtime`의 공개 멤버는 `run`, `aclose`, `health`, `recover_effects`, `resolve_effect`, `abandon_suspended`, `suspended_runs`, `recall_diagnostics`, `security_report`, `closed`, `released`, `posture`, `policy_version`, `release_policy`, `inventory`, `replay_through`, `local`, `development`뿐입니다. `inventory()`는 매니페스트·검사·CLI가 읽는 구성(`RuntimeInventory`: 부품, 등록된 경로, 효과 저널, 릴리스 기준, 분석 설정)을 한 번에 돌려주고, `replay_through(adapter, adapter_id)`는 런타임이 닫혔거나 열린 실행이 있거나 정보 레이블이나 승인이 경로를 지키면 거부하고 아니면 등록된 모든 경로를 녹화 어댑터로 바꿉니다. `effects`, `kernel`, `gate`, `verifiers`, `audit`, `clock`, `profile`, `labels`, `components` 같은 부품 속성과 `issue_receipt`, `seal_receipts`, `end_run`, `run_is_open` 같은 실행 내부 메서드 41개는 `_`로 시작하는 내부 이름이 되었습니다. 공개 API 스냅샷이 이제 클래스의 공개 메서드·속성·열거 멤버까지 고정합니다.
- `Runtime.http_providers`, `Runtime.add_run_closer`, `tystio.agent.bridge.http.attach`를 없앴습니다. HTTP 제공자는 `Runtime.local(providers=...)`·`Runtime.development(providers=...)`로 넘기고 런타임이 클라이언트를 소유해 실행이 끝날 때와 `aclose`에서 닫습니다. `client`가 있는 제공자는 HTTP 제공자로 보고, 호출할 수 없는 `client`나 빈 `resource`는 조용히 건너뛰지 않고 `SdkError`로 거부합니다. 전에는 런타임을 만든 뒤 모듈 전역 표에 붙였습니다.
- `RetryNotSafe`는 키워드 전용 `refusal=`(`RetryRefusal`: `no_record`, `state`, `intent_changed`, `in_flight`)을 받고 `.refusal`로 돌려줍니다. 재시도가 거부되면 `EffectIdConflict` 메시지가 이유를 구체적으로 적습니다(예: 경로나 값이 기록된 의도와 다르면 같은 경로와 인자로 재시도하라고 안내).
- 등록된 도구의 효과 기록은 호출 경로와 관계없이 같습니다. 직접 호출, `ctx.tool`, `ctx.call`이 모두 이름으로 묶고 기본값을 채운 인자를 기록하므로 같은 호출은 같은 effect id와 payload 다이제스트를 갖습니다. 전에는 `ctx.call`만 넘긴 dict를 그대로 기록해, 기본값을 생략한 재시도가 "의도가 다르다"며 거부됐습니다. 등록된 경로의 `ctx.call`·`ctx.retry`에는 인자를 매개변수 이름의 dict로 넘겨야 하고, 인자가 맞지 않으면 날 `TypeError` 대신 `<모듈>: tool: pay.charge: arguments do not match charge(order, amount=1): ...`처럼 경로, 도구, 시그니처를 적은 `SdkError`입니다.
- 내부 클래스 이름을 겹치지 않게 바꿨습니다: `core.mediation.labels.Classification` → `ClassificationLevel`, `core.runs.run_identity.RunScope` → `AdmittedRun`, `core.policy.genesis.StateLogFailed` → `StateAppendFailed`, `ext.analysis.flow.Execution` → `FlowExecution`, `devtools.slots.Slot` → `ImplementationSlot`. `ext.analysis.facts.SourceLocation`은 없애고 `sdk.agents.nodes.SourceLocation`(새 `render()`)을 씁니다.
- 공개 계약에서 내부 판정 도우미를 뺐습니다. 아래 이름은 여전히 import되지만 `__all__`에 없으므로 어느 릴리스에서든 바뀔 수 있습니다. 외부 구현이 타입 서명에 쓰는 이름(`LookupResult`, `BundleValidator` 등), 공개 함수가 내는 예외, 팩과 문서가 쓰는 이름은 그대로 공개입니다.
  - `kernel.effects.state`: `PRE_DISPATCH_STATES`, `UNFINISHED_STATES`, `certainty_of`, `certainty_of_state`. 오류의 확실성은 `sdk.errors.recorded_certainty`로 읽습니다.
  - `kernel.evidence`: `EvidenceView`
  - `kernel.operation`: `AsyncExecutionGuard`, `ExecutionGuard`, `PayloadGuard`, `discard_pending`
  - `kernel.permission`: `PermissionRule`, `isolates_tenants`, `tenant_lookup`
  - `kernel.permission_value`: `permissions_to_json`
  - `kernel.policy.bundle`: `relaxes`
  - `kernel.principal`: `DEFAULT_REPLAY_MAX_ENTRIES`, `MAX_DELEGATION_DEPTH`, `delegation_payload`, `delegation_violation`, `principal_to_json`, `replay_entry_fits`, `require_tenant_id`
  - `kernel.receipts`: `EMPTY_CONTEXT`, `NoRevocations`, `ReceiptState`, `SealedSetState`, `UnqualifiedVerifier`, `context_digest_of`, `declared_evidence_use`, `declared_independence`, `declared_method`, `diagnostic_record_key`, `diagnostics_from_record`, `diagnostics_record`, `signed_receipt_bytes`, `signed_set_bytes`
  - `kernel.signing`: `FIXED_KEY_STATE`, `HmacVerifier`, `hmac_matches`, `hmac_tag`, `is_symmetric`, `key_state_of`, `payload_signature_holds`, `signature_holds`
  - `sdk`: `current_operation_id`(이제 `tystio.agent.sdk`에서 import할 수 없음)
  - `sdk.errors`: `RETRY_SAFE_CERTAINTIES`
  - `sdk.security.config`: `ENVIRONMENT_VARIABLE`, `OUTBOUND_SOURCE_KINDS`, `PRODUCTION`, `production_environment`
  - `sdk.security.release_basis`: `RELEASE_POLICY_INVALID`, `unavailable_release_policy`
  - `sdk.security.signing`(`HmacSigner`, `LabelIssuer`, `ReceiptIssuer`)은 런타임 조립용이라 모듈 전체가 내부입니다.

### 모듈 경로 이동

`tystio.agent.core`를 없애고 다섯 부분으로 나눴습니다(ADR 0007). `kernel`은 시각·IO·잠금·asyncio 없이 값과 판단만 담고, `ports`는 바깥 구현이 맞추는 Protocol, `platform`은 실행 엔진과 포트 구현이 함께 쓰는 프로세스 도구(시각, 식별자, fork 대비, 직렬 스레드, 영속 상태 로그, 승인 원장), `adapters`는 포트의 기본 구현, `_internal/runtime`은 상태를 가진 실행 엔진입니다. `scripts/check_boundary.py`가 `kernel < ports < platform < adapters < _internal < contracts·sdk < …` 층을 검사하고, `adapters`·`bridge`·`ext`가 `_internal`을 import하면 실패합니다(`BND120`). `kernel`과 `ports`에서는 계약 모듈만 Extension이고 `_internal`은 Internal입니다. 등급 목록은 `src/tystio/agent/_surface.py`에 있습니다.

| 옛 경로 | 새 경로 |
|---|---|
| `core.checks`, `core.digest`, `core.values`, `core.text`, `core.signing` | `kernel.checks`, `kernel.digest`, `kernel.values`, `kernel.text`, `kernel.signing` |
| `core.mediation.principal`, `permission`, `permission_value`, `reasons`, `environment` | `kernel.principal`, `kernel.permission`, `kernel.permission_value`, `kernel.reasons`, `kernel.environment` |
| `core.assurance.evidence` / `core.assurance.registry` | `kernel.evidence` / `kernel.dimensions` |
| `core.policy.bundle`, `codec`, `layers` | `kernel.policy.bundle`, `kernel.policy.codec`, `kernel.policy.layers` |
| `core.policy.holder`의 `BundlePhase`, `BundleValidator`, `PolicyView`, `PolicyStateInvalid`, `RevocationNotDurable` / `PolicyVersionSink` / `PolicyHolder` | `kernel.policy.view` / `ports.policy` / `_internal.runtime.policy.holder`(`tystio.agent.app`에서 그대로 가져옴) |
| `core.effects.errors`, `ids`, `state` | `kernel.effects.errors`, `kernel.effects.ids`, `kernel.effects.state` |
| `core.effects.journal`의 Protocol, `EffectMeta`, `JournalWrite`, `JournalTraits`, `journal_traits` / `require_legal_transition` / `EffectSlot`, `effect_slot` | `ports.journal` / `kernel.effects.transitions` / `_internal.runtime.effects.slot` |
| `core.effects.outcome`의 `Transitions` / 나머지 | `_internal.runtime.effects.transitions` / `kernel.effects.outcome` |
| `core.effects.memory` | `adapters.journal.memory` |
| `core.effects`가 다시 내보내던 이름 | 정의한 모듈 (`core.effects` 패키지는 다시 내보내지 않음) |
| `core.effects.managed`, `dispatch`, `access`, `registry` | `_internal.runtime.effects.*` |
| `core.mediation.kernel`의 `Operation`, `Route`, `OperationKind`, `ExecutionMode`, `MediationDenied`, `DeniedBeforeDispatch`, `Adapter`, `Rule`, 가드 형식, `MODEL_ACTION`, `discard_pending` / `Kernel`, `Permit` | `kernel.operation` / `_internal.runtime.mediation` |
| `core.mediation.labels`의 라벨 값과 서명 바이트 / `LabelTracker`, `LabelAuthority`, `DisclosureRule` | `kernel.labels` / `_internal.runtime.labels` |
| `core.mediation.authorization` | `platform.authorization` |
| `core.assurance.receipt`의 영수증 값과 서명 바이트 / `Verifier`, `VerificationCalls`, `RevocationView`, `DiagnosticRecords`, `IssuanceLedger` / `ReceiptAuthority` | `kernel.receipts` / `ports.verification` / `_internal.runtime.receipts` |
| `core.assurance.release`의 정책과 결과 값(`ReasonKind` 공개) / `ReleaseGate` | `kernel.release` / `_internal.runtime.release` |
| `core.audit`의 이벤트와 기록 / 싱크·관찰자·추적 Protocol | `kernel.audit` / `ports.audit` |
| `core.runs.clock`의 `Clock` / `wall_clock` | `kernel.clock` / `platform.clock`(`tystio.agent.sdk`에서도 그대로 가져옴) |
| `core.runs.forking`, `loops`, `offload`, `ids` / 나머지 `core.runs.*`, `core.policy.rules` | `platform.*` / `_internal.runtime.runs.*`, `_internal.runtime.policy.rules` |
| `core.state_log`의 `StateLog`, `StateMode`, `StatePurpose` / 나머지 | `ports.state_log` / `platform.state_log` |

큰 모듈을 관심사별로 나눴습니다. 옛 경로는 남기지 않았으므로 아래 표의 이름은 새 경로에서 import합니다. `tystio.agent.app`, `tystio.agent.sdk` 같은 상위 진입점의 이름은 그대로입니다. 패키지로 나눈 `ext.integrations.otel`은 패키지에서 공개 이름을 내보내므로 `from tystio.agent.ext.integrations.otel import OtelBridge, observe, span_file_provider`는 전처럼 됩니다. `kernel.effects`는 다시 내보내지 않으므로 위 표의 모듈에서 가져옵니다.

| 옛 경로 | 새 경로 |
|---|---|
| `core.policy.bundle`의 `encode_bundle`, `decode_bundle`, `signed_bytes`, `relaxation_payload`, `layer_to_json`, `layer_from_json` | `kernel.policy.codec` |
| `core.policy.bundle`의 `PolicyHolder`, `BundlePhase`, `BundleValidator`, `PolicyStateInvalid`, `RevocationNotDurable`, `PolicyVersionSink` | 위 `core.policy.holder` 줄과 같음 |
| `core.policy.bundle`의 `BundleRule`, `BundlePermissionRule` | `_internal.runtime.policy.rules` |
| `ext.storage.persistence`의 `FileEffectJournal`, `encode_meta`, `decode_meta` | `ext.storage.journal` |
| `ext.storage.persistence`의 `FileHeadAnchor`, `MonotonicCounter`, `StoredAnchor` | `ext.storage.anchor` |
| `ext.storage.persistence`의 `checked_entry_fields`, `encode_entry`, `decode_entry` | `ext.storage.entries` |
| `ext.storage.persistence`의 `FileRecordingLedger` / `JsonRecordStore`, `RecordCorrupt`, `InvalidRecordKey` | `ext.storage.ledger` / `ext.storage.records` |
| `ext.storage.persistence`의 `PersistenceError`, 저널·앵커 예외 (`persistence_policy`는 `JOURNAL_SPEC`·`LEDGER_SPEC`으로) | `ext.storage.errors` |
| `ext.integrations.otel`의 `span_line` | `ext.integrations.otel.export` |
| `ext.integrations.otel`의 span 이름·속성 상수와 함수 | `ext.integrations.otel.mapping` |
| `sdk.execution.runtime`의 `DEFAULT_PRINCIPAL` / `RuntimeHealth` | `sdk.execution.runs` / `sdk.execution.health` |
| `sdk.execution.runtime`의 `RuntimeComponents` / `EffectResolution` | `sdk.execution.wiring` / `sdk.execution.resolution` |
| `sdk.execution.runtime`·`context`가 다시 내보내던 이름(`RunNotActive`, `combine_verdicts` 등) | 정의한 모듈 |
| `devtools`의 `AgentApp`, `load_app` / `build_manifest` / `Slot`, `CandidateReport`, `check_candidate` | `devtools.app` / `devtools.manifest` / `devtools.slots` |
| `devtools`의 `ManifestError` | `tystio.viewer.schema` |
| `bridge.rules` | `bridge.ruleset` (`ruleset_inspector`는 `Ruleset.check`로, `transport_httpx.httpx_transport`는 `HttpxBridge(http, ctx)`로) |
| `blocks.answer`·`blocks.rerank`·`blocks.document`의 `DEFAULT_PROMPT` | `ANSWER_PROMPT`·`RERANK_PROMPT`·`PARSE_PROMPT` |
| `core.effects.errors`·`sdk.agents.decorators`의 `ToolOutcomeUnconfirmed` | `sdk.errors` |
| `sdk.security.config`의 `validate_settings`, `DurableStateFacts`, `InformationFlowDeclaration`, `has_tool_routes`, `durable_state_facts` | `sdk.security.validation` |
| `sdk.security.config`의 `ReleaseBasis`, `FailClosedRule`, `release_basis_of`, `unavailable_release_policy`, `RELEASE_POLICY_INVALID`, `UNKNOWN_DIMENSION`, `UNAVAILABLE_DIMENSION` | `sdk.security.release_basis` |
| `sdk.security.config`의 `SecurityAssembly`, `ProtectionFacts`, `ClosedEffectJournal` | `sdk.security.assembly` |
| `sdk.agents.decorators`의 `Registered`, `register`, `ContextFunction` | `sdk.agents.registered` |
| `sdk.agents.decorators`의 `FunctionVerifier`, `verifier`, `MediatedCheck`, `RuleCheck`, `VerifierOutcome` | `sdk.agents.verifiers` |
| `sdk.execution.context`의 `EffectAuditWriteFailed`, `effect_unaudited` | `sdk.execution.unaudited` |
| `cli.commands`의 명령 처리 함수 | `cli.trace`, `cli.run`, `cli.inspection`, `cli.dev`, 공용 도우미는 `cli.common` |

사용자가 직접 쓰는 이름 중 Internal 모듈에만 있던 것은 공개 모듈에서도 내보냅니다: 정책 번들의 `encode_bundle`·`decode_bundle`은 `tystio.agent.app`, 런타임 용량 `RuntimeLimits`와 `Runtime.local`·`PolicyLayer`가 받는 형식(정보 흐름의 `Destination`, `Declassifier`, `SecurityLabel`, `ClassificationLevel`, 공개 요구의 `Requirement`, `AllOf`, `AnyOf`, `VerificationMethod`), 승인 원장과 그 요구(`ApprovalLedger`, `ApprovalRequirements`, `ApprovalRequirement`, `Decision`, `ApprovalError`, `ApprovalStateInvalid`), 환경 증명 검사(`EnvironmentVerifier`, `EnvironmentProfile`, `Capability`), 승인 요청에 넘길 페이로드 다이제스트를 구하는 `snapshot_of`는 `tystio.agent.sdk`, 직접 구현하는 provider 계약(`ModelProvider`, `ModelRequest`, `chat_model`, `SearchProvider`, `SearchRequest`, `Document`, `SqlProvider`, `SqlQuery`, `Rows`)은 `tystio.agent.blocks.repository`. 최상위 `tystio.agent`(`App`, `Profile` 등, `tystio.agent.app`과 같은 객체)도 `_surface.py`의 Public 목록에 들어갑니다.

### 보안

- 영수증 서명 캐시는 검증기가 밝힌 키 상태와 함께 기억합니다(`key_state`, `core/signing.key_state_of`). 폐기되거나 유효 기간이 지난 키의 영수증은 전에 검증됐어도 거부하고, 키 상태를 밝히지 않는 검증기는 매번 검증합니다.
- `CredentialTransport`는 응답 본문에서도 주입한 키(원문과 URL 인코딩 형태)를 가립니다.
- 모델 프록시가 가득 차도 토큰을 보인 연결은 아직 토큰을 보이지 않은 연결보다 먼저 받습니다. `ProxyEndpoint`의 repr에 토큰이 나오지 않습니다.
- `Replayer(ledger=...)`는 원장이 응답 다이제스트를 보증하는 녹화만 재생하고, 아니면 `RecordingUnvouched`입니다. `FileRecordingLedger`가 `RecordingEntry`를 담습니다. 원장 없이 만든 `Replayer`(CLI의 `--replay` 포함)는 전처럼 저장소를 그대로 믿습니다.
- SQL 정책이 이어진 공통 표(CTE)를 선형 시간에 검사합니다.
- `hwpx`는 ZIP 중앙 디렉터리의 항목 수를 열기 전에 확인합니다.
- CI: Pages 배포 action을 커밋 SHA로, uv·twine·hatchling·pip-audit과 Postgres 이미지를 정확한 버전으로 고정했고, 릴리스는 태그된 커밋이 `main`에 있을 때만 빌드합니다.
- `permissions_for`가 있어도 `tenant_scoped = True`를 선언하지 않은 디렉터리는 테넌트를 격리한다고 보지 않고, 보안 보고서도 그렇게 적습니다. 전에는 선언 없이도 격리한다고 보고했습니다.
- `PrincipalContext`, `SignedDelegation`, `ServicePurpose`, `StaticDirectory.permissions_for`, `ApprovalLedger.request`는 문자열이 아닌 테넌트를 바로 `ValueError`로 거부합니다. 내부에서는 테넌트를 `TenantId`(`kernel.principal`)로 다룹니다.
- `SecurityConfig.audit_principal_key`(32바이트 이상)를 주면 감사 기록의 `principal_id`를 키 지문(`hmac:v1:...`)으로 남깁니다. 보안 보고서의 감사 항목이 요청자 id를 지문으로 남기는지 그대로 남기는지 알립니다(`ProtectionFacts.audit_principals_fingerprinted`).
- 설정만으로 판단할 수 있는 보안 검사(면제, 위임, 재생 방지, 상태 내구성, 감사 키 길이)를 `validate_settings`로 나눠 `App.secure`가 앱을 만들 때 돌립니다. 금지된 옵션이 첫 실행이 아니라 앱을 만들 때 실패합니다. 런타임은 여전히 모든 검사를 돌립니다.
- CI 의존성 감사의 orjson 예외(PYSEC-2026-4403~4406, #26)를 없앴습니다. `langsmith` 0.17.0이 orjson 대신 Trail of Bits의 `meteorjson` 포크를 쓰므로 잠금 파일에 orjson이 없습니다.

- 위임 증명의 재사용 방지 장부가 거절한 이유를 그대로 남깁니다. 상태 저장 실패는 `delegation_replay_state_failed`, 시계 역행은 `delegation_replay_clock_regressed`, 인코딩할 수 없는 키는 `delegation_replay_unencodable`입니다. 전에는 모두 `delegation_replayed`(재사용 공격)로 감사에 남았습니다.
- 환경 증거의 발급 시각이 현재보다 뒤면 `evidence_not_yet_valid`로 거부합니다. 전에는 만료 시각만 보았습니다.
- 상태만 보고 효과의 확실성을 정할 때(`recorded_certainty`, 효과 예외의 `certainty`·`retry_safe`) 그 상태로 끝나는 모든 이력이 같은 답을 내는 경우에만 답하고 나머지는 `unknown`입니다. `authorized`, `dispatched`, `abandoned`가 `unknown`이 되어, 디스패치 뒤에 버려진 효과를 재시도 안전으로 안내하지 않습니다.

### 공개와 권한

- `AgentApp`을 `tystio.agent.app`에서, 효과 저널 앵커 프로토콜 `HeadAnchor`를 `tystio.agent.ext.storage.anchor`에서 공개합니다. 명령줄의 `--app` 함수가 돌려주는 타입과 `FileEffectJournal(anchor=)`가 받는 타입입니다.
- 실행 중에 홀더가 받아들인 정책 번들은 그 실행의 다음 권한 판단과 공개 판정부터 적용됩니다. 감사 기록마다 판단한 정책 버전이 남으므로 한 실행에 두 버전이 보일 수 있습니다. 시험으로 고정했습니다.
- 판정하지 못한(`unknown`) 영수증의 진단도 공개 결과에 실립니다. 검증기가 예외를 내면 `abstain`(또는 사람 검토) 결과의 `diagnostics`에 `verifier_error`와 검증기 id, 예외 타입이 남습니다. 전에는 `fail` 영수증의 진단만 실려, 검증기가 죽어 보류된 이유를 로그에서만 볼 수 있었습니다.
- 이름과 식별자를 받는 공개 생성자는 빈 문자열이나 공백만 있는 값을 거부합니다: `Permission`, `Destination`의 `destination_id`, `Declassifier`의 `declassifier_id`, `Requirement`의 `dimension`, `PrincipalRef`, `PolicyLayer`의 `name`, `Diagnostic`의 `code`, `ExecutionRequest`의 `run_id`·`agent`, `ProxyEndpoint`, `MediatedBoto`·`ExternalTools`·`MediatedHttp`의 `resource`, `register`의 `resource`·`action`. 문자열이 아닌 인자를 함께 받는 생성자도 같습니다: `Operation`의 `resource`·`action`·`payload_digest`, `Permit`, `ServicePurpose`, `SignedDelegation`의 `nonce`·`issuer_id`, `PolicyBundle`·`RelaxationApproval`의 `bundle_id`, `Receipt`·`SealedReceiptSet`의 식별자와 다이제스트(서명 전 `tag`는 빈 값 허용), `AuditEvent`, `EffectOutcome`·`JournalWrite`·`EffectSlot`·`EffectMeta`, `ExecutionResult`·`GateResult`·`ResultObservation`의 `run_id`, `McpTool`·`DescribedTool`·`LangChainModel`·`LangChainTool`의 이름, `FoundPack`, `Recording`·`RecordingEntry`·`Recorder`의 식별자, `StoredAnchor`, `ParsedTag`, 각 발급자·`ReceiptAuthority`의 `issuer_id`·`policy_version`, `ApprovalLedger`의 `policy_version`, `HumanReviewVerifier`의 `dimension_id`·`claim`. 블록 호출도 같습니다: `date`의 `expression`, `retrieve`의 `query`, `entity.link`의 `mention`·`kind`, `pii` 패턴의 종류 이름, `PostgresEffectJournal`의 `owner_id`. 전에 `date`·`retrieve`·`entity.link`는 메시지가 `must not be empty`였고 문자열이 아닌 값에 `AttributeError`를 냈으며, `pii` 패턴의 종류 이름과 `owner_id`는 공백만 있는 값을 받았습니다. 빈 테넌트 id는 지정되지 않은 테넌트라서 그대로 받습니다. 거부 메시지는 모두 `<모듈>: <필드>: must be a non-empty string`입니다. 전에는 빈 권한이나 빈 주체가 그대로 만들어져 아무것도 허용하지 않거나 감사 기록에서 구분되지 않았습니다.
- 감사 기록 실패로 막힌 공개(`audit_unavailable`)를 실행의 마지막 공개 결정으로 남깁니다. 전에는 백엔드가 이 결정을 보지 못해 검증되지 않은 출력으로 실행을 `completed`로 끝냈습니다.
- `run_tool`은 검사를 넘기지 않아도 프로필의 `guardrail.baseline`을 두 단계 모두에서 돌립니다. `baseline` 키워드 인자를 더했습니다.
- `PatternCheck`는 튜플·dataclass·`Decimal`도 읽고, 읽을 수 없는 대상은 `not_readable`로 막습니다. 전에는 `tuple[Document, ...]`을 그대로 통과시켰습니다.
- `require_released_returns`는 이 실행의 `ctx.release`가 만들지 않은 보류 결과를 거부합니다.
- 백엔드는 에이전트가 돌려준 `ReleaseResult`의 결정으로 실행 상태를 정합니다. 전에는 앞서 공개된 결과를 돌려줘도 뒤의 공개가 보류되면 마지막 판정을 따라 실행을 `failed`로 끝냈습니다.
- 인코딩할 수 없는 승인 요청은 기록하기 전에 `approval_field_unencodable`로 거부해, 요청 하나가 승인 원장을 멈추지 못합니다. `decide()`는 등록된 요청으로 다이제스트를 만듭니다.
- 디스패치 시작을 기록하지 못하면 permit을 취소합니다(`Kernel.cancel`). 전에는 저널 장애 뒤 `permit_capacity_exceeded`가 TTL까지 이어졌습니다.
- 직렬화할 수 없는 번들·기밀 해제 승인·환경 증거는 예외 대신 거부로 답합니다.
- `strict_json`은 무한대로 넘치는 수 리터럴(`1e999`)을 거부합니다.
- `SpanInSourceVerifier`는 텍스트가 빈 엔터티를 통과시키지 않고, `ReconciliationVerifier`는 비교할 수 없는 레코드에 예외 대신 UNKNOWN으로 답합니다.
- 순수 팩 도구가 `key_scope="call"`을 선언해 `App.secure`가 21개 팩을 모두 받습니다(전에는 17개를 거부).
- `Pack.permissions()`가 팩의 도구(또는 고른 일부)를 명시적인 `Permission`으로 펼치고, `StaticDirectory.granted()`로 보안 보고서가 디렉터리가 허용한 경로 수를 셉니다.
- 영수증 발급·보관과 공개 판정 절차를 `Context`에서 `sdk/execution/receipts.py`로 옮겼습니다. `ctx.verify`와 `ctx.release`의 동작은 같고, `Context`는 1,025줄에서 845줄이 되었습니다. 검증기가 쓰는 호출 객체는 `MediatedVerificationCalls`(`sdk/execution/receipts.py`)입니다.
- `Context`, 백엔드, 도구 키, HTTP 브리지가 `Runtime`의 내부 상태(`_runs`, `_security`, `_http_providers`)를 직접 만지지 않고 `end_run`·`run_is_open`·`effect_journal_volatile`·`effect_keys_required`·`http_providers`를 씁니다. 실행을 어떻게 끝낼지는 `RunAdmission.end`가 정합니다. `runtime.py` 밖에서 이 상태를 만지면 테스트가 실패합니다.
- 커널은 잠금 하나를 그대로 씁니다. 가드가 기다리는 동안 정책이 바뀌거나 어댑터가 바뀌면 `binding_changed`로 거부하고, permit 하나는 동시에 실행해도 한 번만 디스패치되며, 정책을 다시 읽는 중에 옛 정책의 permit이 디스패치되지 않는다는 것을 테스트로 고정했습니다.
- `VerificationResult`와 `Receipt`에 `revisable`(기본 `True`)이 생겼습니다. `revisable=False`는 서명에 들어가 바꿀 수 없습니다. 기본값인 영수증의 서명 바이트는 그대로입니다.
- `Setting`은 `enforce=`로 프로필 값을 커널의 페이로드 가드로 만들 수 있습니다.
- 공개 판정의 정책과 정책 버전을 `PolicyHolder.view()` 한 번으로 읽습니다. 전에는 거부 사유와 유효 정책을 따로 읽어, 사이에 번들이 폐기되거나 만료되면 `bundle_revoked`·`bundle_expired` 대신 `no_policy_bundle`로 막았습니다.
- 같은 결정 안에서는 위조·대상 불일치 같은 사유가 검증 미달(`failed:` 등)보다 앞섭니다. 전에는 사유를 이름순으로 골라 `failed:`가 `forged_receipt:`를 가렸고, `allow_unenforced_release`에서 위조 영수증이 섞인 결과가 공개될 수 있었습니다. 게이트는 사유를 종류로 분류하고, 문자열이 검증 미달인지는 `kernel.release.is_shortfall_reason`으로 봅니다.
- `GuardrailVerifier`·`GroundingVerifier`는 검사할 필드가 없으면 `field_missing`으로 UNKNOWN입니다. 전에는 가드레일이 PASS했고, grounding은 judge에게 `None`을 물었습니다.
- `@block(grants=...)`는 `BLOCK_COMPLETED`와 결과 관찰자보다 먼저 grant를 검증하고, 실패하면 `BLOCK_FAILED`로 기록합니다.
- 기본 PII 패턴은 ASCII가 아닌 이메일 아이디(`josé@…`)를 찾고 통째로 가립니다. 카드 번호는 대시류·`/`·`_`·두세 칸 공백으로 나뉘어도 찾고, 이 구분자는 Luhn 검사를 통과해야 합니다.
- `calculate`는 `/`·`**`와 이미 반올림된 값을 쓰는 연산만 반올림합니다. `x + 1/1`처럼 정확해야 할 덧셈은 28자리를 넘으면 거부하고, 부호 바꾸기는 정확합니다.
- 정적 분석기는 helper의 `*args`·`**kwargs`로 넘어간 컨텍스트를 `unresolved`로 보고합니다. 전에는 아무것도 따라가지 않고 증명됐다고 했습니다.

### 실행과 종료

- 한 실행이 결과를 많이 내도(`ctx.release`) 걸리는 시간이 결과 수에 비례합니다. 전에는 새 영수증마다 앞서 받은 영수증 전부의 서명과 상태를 검사한 뒤에야 같은 검사의 영수증인지 비교해서, 결과 1,000개에 3초 가까이 걸렸습니다. 이제 대상과 검증기가 같은 영수증만 서명을 검사합니다.
- `ExecutionRequest`는 만들 때 받은 입력의 사본을 기록합니다. 전에는 호출자가 나중에 입력을 바꾸면 기록된 입력과 다이제스트가 함께 바뀌었습니다.
- 끝난 실행에서는 `ProviderClients.client`가 클라이언트를 열기 전에 `RunNotActive`로 거부합니다. 전에는 HTTP 브리지만 확인해서, 다른 경로로 연 클라이언트가 실행이 닫은 뒤에 남았습니다. 내부 함수 `require_run_active`는 없앴습니다.
- `RuntimeLimits`는 모든 한도를 만들 때 1 이상인지 검사합니다. 전에는 `max_outstanding_permits`와 `max_evidence_records`가 0을 받았습니다.
- 정적 정책 층(`policy_layers`)이 등록되지 않은 차원을 가리키면 런타임을 만들 때 `SecurityConfigurationError`(`policy_layers: ...`)입니다. 전에는 런타임이 만들어진 뒤 모든 송출이 거부되었습니다.
- `schema_of`는 dataclass 필드의 `Annotated` 설명을 읽습니다.

- 컨텍스트의 `Frame`은 바뀌는 목록을 갖지 않습니다. 호출 안에서 쥔 영수증은 `InvocationScope.held`에 두고, 에이전트 호출에 들어갈 때 복사합니다. 실행 엔진(`sdk/execution`, `sdk/agents`, `sdk/release`) 밖의 코드는 `frame_of`·`derived`·`services_of`를 쓰지 않습니다(`scripts/check_structure.py` `STR108`). HTTP 브리지는 `run_clients`(`sdk/execution/providers.py`)로 실행의 제공자를 읽습니다.
- 런타임은 고정된 `RuntimeConfig`(`sdk/execution/config.py`) 하나에서 만들어집니다. `Runtime.local`은 인자를 이 값으로 묶어 `assemble_runtime`(`sdk/execution/assembly.py`)에 넘기고, 실행 엔진(`Kernel`, `ReleaseGate`, `ManagedEffect`, `AuditEmitter` 등)은 조립 모듈에서만 만듭니다(`scripts/check_structure.py` `STR107`). 넘긴 목록과 사전은 복사해 두므로 만든 뒤 원본을 바꿔도 런타임에 닿지 않습니다.
- `tystio.agent.sdk.testing.running()`은 연 런타임을 끝에서 닫습니다. `OutputGate`는 `aclose()`와 `async with`를 가지며, 스스로 만든 런타임만 닫고 `runtime=`으로 받은 런타임은 그대로 둡니다. `Runtime.development`와 `runtime=` 없는 `OutputGate`는 보안 설정·정책 층·등록부를 한 함수에서 만듭니다.
- `App.run`과 `OutputGate.check`는 호출마다 새 이벤트 루프를 만들지 않고, 객체가 소유한 루프 하나(전용 스레드)에서 모든 동기 호출을 돌립니다. 여러 스레드가 같은 객체를 동시에 불러도 같은 루프를 씁니다. 동기로 쓴 객체는 `app.close()`·`gate.close()`로 닫고, 그 뒤 다른 루프에서 `aclose()`를 부르면 `SdkError`입니다(ADR 0008).
- `App.aclose()`는 한 번만 닫습니다. 닫힌 App은 `closed`가 참이고, 등록(`model`, `provider`, `include`, `tool`, `check`, `agent`)과 실행을 `RuntimeClosed`로 거부합니다. 전에는 런타임을 만들기 전에 닫으면 App이 닫힌 것을 기억하지 않아, 닫은 뒤에도 등록과 실행이 되었고 두 번 닫으면 Provider를 두 번 닫았습니다.
- `runtime.resolve_effect`를 저널이 거부하면(그사이 다른 운영자가 정한 경우 등) `operation.authorized` 뒤에 `operation.failed`를 남깁니다. 전에는 허가 기록만 남았습니다.
- 개발용 모델 함수(`Runtime.development(models=)`)가 NaN이나 무한대를 돌려주면 `UnverifiableValue`입니다. 전에는 `ValueError`가 그대로 나왔습니다.
- `NativeBackend`와 `JournaledBackend`도 `Runtime.run`과 같은 실행 범위로 실행을 열고 닫습니다. 전에는 백엔드 실행이 `add_run_closer`로 등록한 정리(예: `bridge.http.client`의 실행별 HTTP 클라이언트)를 부르지 않았고, 실행 안에서 `current_run()`이 `None`이었습니다.
- 멈춘 프로세스가 남긴 효과를 복구합니다. 한 프로세스가 잠그는 영속 저널(`FileEffectJournal`)은 첫 실행 전에 한 번 `arecover`를 돌려, 기록만 된 효과는 `abandoned`, 보낸 뒤 결과를 모르는 효과는 `unknown`으로 닫고 경고 로그를 남깁니다. `unknown`은 `runtime.resolve_effect`로 정합니다. 공유 저널은 다른 프로세스가 아직 보내는 중일 수 있어 자동으로 복구하지 않고, 운영자가 `await runtime.recover_effects()`를 부릅니다. 메모리 저널은 복구하지 않습니다.
- `RuntimeHealth.stalled_effects`는 이 프로세스의 어떤 호출도 잡고 있지 않은 미완료 효과 수이고, 0이 아니면 `detail`에 `effects_stalled:N`이 붙습니다.
- `JournaledBackend`가 위임 사슬이 있는 principal을 저장하고 다시 읽습니다. 성공한 `ctx.retry`를 추적해 실행이 `review_required`로 남지 않습니다.
- `@block` 안에서 받은 영수증을 바깥 에이전트의 `ctx.release`가 씁니다.
- 백엔드 실행이 취소되면 `run.failed`를 기록하고, `Exception`이 아닌 예외로 끝난 실행도 `run.failed`입니다.
- `aclose`가 실패하거나 취소돼도 다시 부르면 닫고, 실행 안에서 `aclose(drain_seconds=...)`를 불러도 부른 실행을 취소하지 않습니다.
- 기본 `policy_scope`에서 자식 에이전트의 공개 결과를 그대로 돌려주는 오케스트레이터가 완료됩니다.
- 이스케이프된 실행 id가 다른 실행의 옛 형식 효과 키를 가져가지 않습니다.
- 설명이 붙은 `Decimal` 매개변수도 스키마에서 문자열이고, float로 바꿀 수 없는 큰 정수는 `ValueError`입니다.
- 백엔드(`NativeBackend`, `JournaledBackend`)로 실행한 run도 `runtime.run`과 같은 drain·종료 경로를 씁니다. 닫는 시간 안에 끝나지 않는 작업이 남으면 오류를 내기 전에 `RUN_FAILED`를 기록합니다.
- 비동기 감사 싱크에서 실행 종료를 기록하는 중에 취소되면 기록을 마친 뒤 취소를 전달합니다. 종료 기록이 실패하면 run id는 정지됩니다(`run_id_suspended`).
- 위임은 run id가 이미 쓰이고 있을 때(`RunIdActive`)만 다른 id를 시도하고, 런타임이 닫히는 중이면 `RuntimeClosed`를 바로 냅니다.
- `Runtime.aclose(drain_seconds=...)`가 다른 이벤트 루프의 실행도 놓치지 않고 기다립니다. drain이 실패해도 다음 `aclose`는 감사 싱크와 저널을 닫습니다.
- 재개한 실행에서 기록된 의도와 다른 도구 호출을 `RetryNotSafe`로 거부할 때 `OPERATION_FAILED`를 남깁니다. 미뤄 둔 `POLICY_CHANGED`는 여러 이벤트 루프에서도 한 번만 기록합니다.
- `ManagedEffect.retry`는 기록이 없는 효과를 `RetryNotSafe`로 거부합니다. `InMemoryJournal`은 run의 정산된 호출을 버릴 때 아직 열린 재시도 세대의 원래 기록을 지우지 않습니다.
- 효과 저널은 `durable`로 재시작 뒤에도 효과를 지키는지 밝힙니다(`InMemoryJournal`은 `False`, `FileEffectJournal`·`PostgresEffectJournal`은 `True`). 밝히지 않은 저널은 전처럼 영속 저널로 봅니다.
- `Runtime`의 `require_released_returns`·`allow_agent_cycles`에 bool이 아닌 값을 주면 `ValueError`, `RuntimeLimits`는 bool 값을 거부합니다. `SecurityConfigurationError`, `StreamError`, `RemoteContractViolation`은 `SdkError`의 하위 클래스입니다.
- 백엔드는 에이전트가 돌려준 보류 결과가 이 실행의 판정이면 마지막 공개가 아니어도 그 결과로 실행 상태를 정합니다. 전에는 외부 결과로 보고 실패시켰습니다.
- `ExecutionRequest`·`ExecutionResult`·`AgentRegistry` 등 `sdk/execution/_records.py`의 오류 메시지는 `sdk/execution/_records.py:`로 시작합니다. 전에는 `sdk/execution/backend.py:`였습니다.
- 감사 싱크와 오프로드 스레드가 fork 전 `QUIESCE_SECONDS` 안에 작업을 멈추지 못하면 stderr에 한 줄을 쓰고 `Quiesce.unquiesced_forks`를 셉니다. 전에는 아무 흔적 없이 fork했습니다.
- `make bench`의 `mixed-load` 두 시나리오는 함께 돌아 메모리를 따로 잴 수 없으므로 `mem=n/a`(`--json`은 `null`)로 적습니다. 전에는 재지 않은 `0.0KB`를 적었습니다.
- `reconcile`은 문자열로 온 조회 결과(`"not_applied"`)도 dispatch가 끝났는지 확인합니다. 전에는 이 확인을 건너뛰어, 진행 중일 수 있는 효과를 `retry`가 다시 실행할 수 있었습니다. `LookupResult`가 아닌 답은 UNKNOWN입니다.
- 저널의 `max_dispatch_seconds`는 NaN과 무한대를 거부합니다.
- 다른 프로세스와 공유하는(또는 `max_dispatch_seconds`를 밝힌) 저널에 `dispatch_settled`가 없으면, 그 검사에 기대는 첫 순간에 `JournalCapabilityWarning`(`_internal.runtime.effects.managed`, Internal)을 냅니다. 그런 저널에서는 진행 중인 dispatch를 끝난 것으로 보아 한 번만 실행한다는 보장이 약해집니다. 다음 메이저에서 오류로 바꿀 예정입니다.

- 첫 실행 전 저널 복구(`FirstRecovery`, `sdk/execution/recovery.py`)는 한 번만 돌고, 여러 이벤트 루프에서 동시에 들어온 실행이 모두 그 복구가 끝날 때까지 기다립니다. 복구가 실패하면 기다리던 실행과 이후 실행이 모두 `JournalRecoveryFailed`(`SdkError`, 원인 예외를 `__cause__`로 가짐)이고, `runtime.recover_effects()`(또는 `JournaledBackend.arecover_interrupted()`)가 성공해야 실행이 다시 열립니다. 기다리던 실행이 취소돼도 복구는 계속되고, 복구 작업이 취소되면 다음 실행이 다시 시작합니다. 런타임을 닫을 때는 진행 중인 복구를 기다린 뒤 저널을 닫습니다. 전에는 완료 표시를 복구 전에 해서, 복구가 실패하거나 늦어지면 다른 실행이 복구 없이 진행했습니다.
- `max_verifications_in_flight`는 런타임 전체의 상한입니다. 여러 이벤트 루프(스레드마다 `asyncio.run` 등)에서 실행해도 동시에 도는 검증 수가 이 값을 넘지 않습니다(`SharedSemaphore`, `platform/loops.py`). 전에는 루프마다 세마포어를 따로 두어 루프 세 개면 상한 1이 3이 되었습니다. `ThreadedAuditSink`의 `max_pending`도 루프를 합쳐 셉니다.
- 정책 변경(`policy.changed`)을 쓰는 중이면 다른 이벤트 루프의 이벤트도 그 기록이 끝날 때까지 기다립니다. 정책 변경 기록 잠금이 루프마다 따로 있었고 대기열이 비었는지만 보아서, 다른 루프의 이벤트가 새 정책 버전으로 `policy.changed`보다 먼저 기록될 수 있었습니다(`ThreadedAuditSink`가 아닌 싱크).
- HTTP 브리지의 루프별 전송을 닫을 때 하나가 실패하거나 취소돼도 나머지 전송을 모두 닫고, 첫 실패를 냅니다. 전에는 나머지가 닫히지 않은 채 다시 닫을 수도 없었습니다.
- `App.close()`와 `OutputGate.close()`는 `aclose()`가 실패해도 루프 스레드를 멈추고 루프를 닫은 뒤 그 예외를 냅니다. 닫기 전에 루프에 남은 호출을 취소하고(그 호출을 기다리던 동기 호출은 `SdkError`), 비동기 생성기와 기본 실행기도 닫습니다. 실패한 뒤 다시 `close()`를 부르면 새 루프에서 `aclose()`를 다시 돌립니다. 전에는 `aclose()`가 실패하면 루프와 스레드가 그대로 남았습니다.

### 기록과 저장

- `JsonlAuditSink`는 크래시로 잘린 마지막 줄이 감사 기록이 아니면 다음 기록을 쓰기 전에 잘라 냅니다. 전에는 잘린 조각을 줄로 마감해서, 그 뒤로 `events_for_run`이 그 로그를 늘 거부했습니다. 줄바꿈만 빠진 온전한 기록은 남깁니다.
- 관측 텍스트가 엄격한 JSON이 아니면(NaN, 중복 키, 깊은 중첩) 통째로 가립니다. 전에는 헤더와 쿼리 값을 그대로 기록했습니다. 문자열 쿼리, 쌍이 아닌 쿼리 항목, 최상위 문자열, 객체 키도 가립니다.
- `FileStateLog.append`를 직렬화하고, 아웃박스 백로그는 로그 잠금 아래에서 읽습니다. 레코드 키와 해시 패턴은 끝의 줄바꿈을 받지 않습니다.
- 정적 분석기는 다시 바인딩된 상수와 컨텍스트가 아닌 객체의 `.parallel`을 `proven`으로 보지 않습니다.
- `SpanFileExporter`는 쓸 수 없는 span을 빼고 나머지를 쓴 뒤 `FAILURE`를 돌려줍니다. `openai_embedding`은 `usage` 없는 응답을 받습니다. Postgres 저널은 모르는 저장 값을 `JournalUnavailable`로 알리고, 임대 갱신 스레드는 오류 뒤에도 계속 돕니다.
- `FileRecordVault`는 목록을 읽은 뒤 지워진 녹화를 없는 것으로 봅니다. 감사 아웃박스는 다 보낸 로그를 비우고 동기화한 뒤 오프셋을 0으로 적습니다.
- MCP 도구 스키마의 지문을 정규 JSON으로 만듭니다. `PostgresEffectJournal`에 `statement_timeout_seconds`를 더했습니다.
- 지속 효과 저널도 끝난 실행의 정산된 호출별 효과를 잊습니다. `PostgresEffectJournal`은 실행마다 시작한 호출 id를 기억해 기본 키로 지우고, 지우기는 저널의 직렬 스레드에서 돌아 이벤트 루프를 막지 않습니다. `FileEffectJournal`은 열 때 끝난 실행의 정산된 효과를 버리고 해시 사슬을 잇는 스냅샷 레코드 하나로 파일을 바꿉니다. 옛 파일은 `<이름>.<번호>.archive`로 남으니 보존 기간에 맞춰 직접 지워야 합니다.
- 마지막 이벤트 뒤에 바꾼 정책 버전을 비동기 감사 싱크가 기록하지 못하고 닫히던 문제를 고쳤습니다. `aclose`가 남은 `policy.changed`를 먼저 쓰고, 쓰지 못하면 싱크를 열어 둔 채 `AuditWriteFailed`를 냅니다.
- 비동기 감사 싱크에서 정책 버전을 여러 번 바꾼 뒤 기록하면 모든 `policy.changed` 이벤트의 `policy_version`이 마지막 버전이었습니다. 이제 각 이벤트가 그 변경으로 바뀐 버전을 적고, 동기 싱크와 같은 이벤트를 남깁니다.
- 동기 감사 싱크가 끊긴 동안 정책을 여러 번 바꾸면 마지막 변경만 남았습니다. 이제 비동기 싱크와 같은 대기열에 쌓아 모든 변경을 순서대로 기록합니다.
- outbox 회전이 중간에 끊겨도 그 뒤에 쌓인 기록을 잃지 않습니다. offset 파일에 마지막으로 보낸 줄의 길이와 SHA-256을 함께 적고, 맞지 않으면 처음부터 보냅니다. 숫자만 적힌 이전 형식도 읽습니다.
- 바뀐 MCP 세션에서 늦게 온 오류가 새 세션을 닫지 않습니다.
- 파일 저널 압축이 원본에 보관 이름을 건 뒤 교체 전에 끊기면, 다음에 열 때 그 보관 이름을 지우고 엽니다. 전에는 링크가 둘인 파일이라 손으로 지울 때까지 열리지 않았습니다.
- `RecordVault`·`FileRecordVault.store`가 잠금 전에 실패해도 녹화 자리 예약을 돌려줍니다.
- 파일 저널은 레코드를 인증하지 않는 앵커 뒤에서는 열 때 압축하지 않고, 첫 줄이 압축 snapshot인 파일을 그런 앵커 뒤에서 열지 않습니다. 전에는 위조한 snapshot 한 줄로 앵커 이전의 기록을 모두 지울 수 있었습니다.
- 압축으로 파일을 바꾼 뒤 디렉터리 동기화나 앵커 쓰기가 실패하면 저널을 닫고 그 오류를 생성자에서 올립니다. 전에는 "파일을 그대로 뒀다"고 기록하고 닫힌 저널을 돌려줬습니다.
- `Runtime.reconcile_effect(effect_id, lookup, *, operator)`가 생겼습니다. `recovery=RecoveryMode.STATUS_LOOKUP`인 `unknown` 효과를 제공자 조회 결과(`LookupResult`)로 확정합니다. `applied`는 `confirmed`, 호출 기한이 지난 `not_applied`는 `failed`, `uncertain`은 `human_review`이며, 조회가 실패하거나 다른 값을 돌려주면 `unknown`으로 둡니다. `resolve_effect`처럼 운영자 이름으로 감사 기록을 남깁니다. 전에는 `STATUS_LOOKUP`을 골라도 조정할 공개 경로가 없어 `NONE`과 같았습니다.

### 브리지와 CLI

- `tystio-agent pack list`는 설치된 배포본 두 개가 같은 팩 이름을 선언하면 둘 다 오류로 적고 종료 코드 1입니다. 전에는 같은 이름을 두 줄로 보여 주기만 했습니다.
- `tystio-agent --version`이 설치된 배포본의 버전을 출력합니다.
- 등록되지 않은 경로와 키 없는 도구의 오류가 `app.model`, `app.provider`, `@app.tool`을 안내합니다. 전에는 `Runtime.development(providers=...)`와 `register(...)`만 안내했습니다.
- `tystio-agent manifest`와 `dev`의 그래프는 현재 디렉터리 아래(`site-packages` 밖)의 표시 없는 헬퍼 함수를 따라 들어가, 그 안의 도구·모델·블록 호출을 부른 쪽 노드의 간선으로 그립니다. 조건 안에서 부른 헬퍼의 호출은 `possible`입니다. 전에는 헬퍼를 거친 호출이 그래프에서 빠지고 그 경로에 `route_unreferenced`가 붙었습니다. tystio-viewer의 분석 규칙과 같습니다.
- 매니페스트에서 `@app.check`로 등록한 검증기 노드의 `location.file`은 검사를 정의한 파일입니다. 전에는 감싼 함수의 파일(`tystio/agent/app/checks.py`)에 정의한 파일의 줄 번호를 붙여 viewer가 엉뚱한 위치를 보였습니다.
- `tystio-agent check --static`은 앱 팩토리 함수 안에서 정의한 에이전트도 찾습니다. 전에는 모듈 최상위 함수만 찾아 명령줄 가이드의 `support.py`에서 `agent function 'answer' not found`로 실패했습니다.
- 팩이 하나도 설치되지 않았을 때 `tystio-agent pack list`는 코어 extra로 팩을 설치하라고 안내합니다(`pip install 'tystio-agent[ko,pdf]'`).
- `model_proxy`는 요청을 직접 짠 파서 대신 h11로 읽습니다. `anthropic`·`claude-agent-sdk` extra에 `h11`이 들어갑니다(httpx2가 이미 설치하던 배포본). h11이 받아 주지만 프록시는 거부하는 요청은 그대로 거부합니다: `Transfer-Encoding`과 `Content-Length`가 함께 온 요청, 접힌 헤더 줄, 64 KiB를 넘는 머리(한 번에 와도), HTTP/1.1 밖의 버전, origin-form 밖의 대상. 이제 `Host`가 없는 요청과 `HTTP/2` 요청줄은 400이며(전에는 `Host` 없이 받고, `HTTP/2`는 505), 잘못된 요청줄과 헤더의 오류 메시지는 `request head is not valid HTTP/1.1`입니다.
- ASCII 밖의 헤더 바이트가 중재 클라이언트와 프록시를 그대로 지납니다. 전에는 업스트림 호출 뒤 `UnicodeEncodeError`가 났습니다.
- `run --json`은 감사 로그를 읽을 수 없어도 응답을 씁니다. 잘못된 span 줄 하나가 `trace`를 끝내지 않습니다.
- `EnvironmentTransport`는 이벤트 루프마다 연결 풀을 따로 두고, `aclose`를 부른 루프나 끝나는 루프에서 그 풀을 닫습니다.
- 중재 도구 결과는 `json_value`로 JSON이 됩니다. `manifest`와 `run --json`은 앱을 불러오는 동안의 출력을 표준 오류로 보냅니다.
- 모델 SDK 중재(`transport`, `bedrock_boto`, `proxy`)는 상류 응답을 끝까지(기본 32 MiB) 받은 뒤 한 번에 돌려줍니다. 스트리밍 요청도 응답이 다 도착한 뒤 전달됩니다.
- manifest 진단 `unmediated_client`는 `http_client=`에 중재 팩토리 호출을 직접 넘긴 경우만 중재된 것으로 보고, `anthropic_client(ctx)`나 `http.client(ctx, provider)`를 안내합니다.
- `tystio-agent pack list --load`는 팩의 extra가 설치되지 않아 불러오지 못하면(`tystio` 밖의 모듈이 없을 때) 실패 대신 `NEEDS EXTRA`(JSON은 `missing`)로 적고 종료 코드 0을 냅니다.
- `unmediated_client`는 `AzureOpenAI`·`AsyncAzureOpenAI`와 pydantic-ai의 `OpenAIProvider`·`AnthropicProvider`도 `http_client=`로 검사하고, `http_client=`가 없는 SDK 클라이언트(`genai.Client`, `Mistral`, cohere `ClientV2`·`AsyncClientV2`·`cohere.Client`·`cohere.AsyncClient`, `ollama.Client`·`ollama.AsyncClient`)를 직접 만들면 `gemini_client(ctx)` 등 해당 브리지 함수를 안내합니다. `Client`처럼 흔한 이름은 모듈 이름이 붙은 호출이나 그 모듈에서 import한 이름만 봅니다(`from ollama import AsyncClient`, `google.genai.Client`).
- `tystio-agent trace`·`check`·`dev`의 도움말을 보탰습니다.
- `gemini`·`mistral`·`cohere`·`ollama` extra에 `anthropic_client`와 같은 꼴의 클라이언트 함수를 더했습니다: `tystio.agent.bridge.gemini.gemini_client`(`Client(...).aio`, Vertex AI 포함), `bridge.mistral.mistral_client`(비동기 메서드만 중재하고 동기 호출은 `SdkError`로 거부), `bridge.cohere.cohere_client`(`AsyncClientV2`), `bridge.ollama.ollama_client`(`AsyncClient`). 모두 `app.provider(..., kind="model")`로 등록한 공급자를 거쳐 `model_call`로 감사되고, 등록하지 않은 오리진은 나가기 전에 거부됩니다. httpx를 쓰는 SDK(cohere, ollama)는 새 `transport_httpx.httpx_transport(client)`로 실행의 중재 클라이언트를 쓰고 환경 변수의 프록시를 따르지 않습니다.
- Azure OpenAI, vLLM, Groq 같은 OpenAI 호환 서버와 Vertex AI의 지역 오리진을 중재 경로로 쓰는 테스트를 더했습니다. Azure `api-key`는 `CredentialTransport(header="api-key")`로 상류에서만 붙이고 감사 기록에 남지 않습니다.
- OpenAI Agents SDK 브리지 `bridge/openai_agents.py`를 더했습니다. `function_tools(ctx, tools)`는 등록한 도구를 `ctx.call`로 실행하는 `FunctionTool`로 만들고, `run_config(ctx, model)`은 모든 에이전트의 모델 호출을 등록된 `openai` 공급자로 보내며 중재되지 않는 추적 내보내기를 끕니다(`agents_model`로 모델만 만들 수도 있습니다). 중재가 거부한 도구 호출은 실행을 실패시킵니다.
- pydantic-ai 브리지 `bridge/pydantic_ai.py`와 extra `pydantic-ai`를 더했습니다. `pydantic_tools(ctx, tools)`는 등록한 도구를 `ctx.call`로 실행하는 pydantic-ai `Tool`로 만들고, `openai_provider(ctx)`는 등록된 공급자의 중재 클라이언트를 쓰는 `OpenAIProvider`를 만듭니다. `claude_tools`와 두 브리지는 도구 이름·설명·스키마를 `bridge/tools.described_tools` 하나로 만듭니다.
- `tystio-agent check --static`이 각 에이전트의 소스를 런타임의 분석 설정으로 정적 분석합니다. 결과는 error(위반), unknown(판단 불가), warning(미룸), ok(증명)로 적고, error가 있을 때만 종료 코드 4입니다. JSON 출력에 `static` 키가 붙습니다. 개발용 조언이며 런타임 검사를 대신하지 않습니다.
- `tystio-agent run --json --fail-on-block`은 막힌 공개에 종료 코드 3입니다.
- `tystio-viewer` 없이 `check`·`check --static`·`run --app`을 실행하면 `pip install 'tystio-agent[viewer]'`를 안내하는 사용법 오류(종료 코드 2)입니다. 전에는 `ModuleNotFoundError`로 종료 코드 1이었습니다.

### 팩

- 팩은 코어를 `contracts`, `sdk`, `blocks`, `bridge`와 `tystio.agent.app.pack`의 `Pack`에서만 import합니다(`scripts/check_boundary.py`가 검사). `tystio.agent.sdk`가 `json_value`, `json_object`, `strict_json`을 내보내고, 팩은 `kernel` 같은 코어 내부를 직접 쓰지 않습니다. `finance`·`pdf`·`dart`·`ecos`·`kosis`는 인자 검사(`is_count` 등)를 `packs/_shared`에서 가져오는 공용 코드 팩이 되었습니다.
- 팩 공용 코드는 wheel에 `tystio.packs._shared` 하나로 들어갑니다. 전에는 공용 코드를 쓰는 팩마다 자기 사본(`tystio.packs.<팩>._shared`)을 담았습니다.
- 코어가 팩에 기대던 곳을 없앴습니다. 코어 테스트는 팩을 import하지 않고(예외 없음), 공개 API 스냅샷은 코어(`tests/project/public_surface.json`)와 팩(`packs/_shared/tests/public_surface.json`)으로 나뉘었으며, Slot Filling 레시피 예제는 `ko` 팩 없이 돕니다. `packs/`를 떼어 내도 코어의 런타임 테스트가 통과합니다. 선형 시간 테스트 도우미 `size_growth`, `text_growth`, `GROWTH`, `LINEAR_LIMIT`는 `tystio.agent.sdk.testing`에서 공개합니다(전에는 저장소 안의 `scaling` 모듈).
- 저장소 검사가 코어와 팩 어느 한쪽 없이도 돕니다. `make lint`·`make typecheck`·테스트를 `packs/` 없는 사본과 `src/` 없는(코어를 wheel로 설치한) 사본에서 확인했습니다. 죽은 코드 검사는 `scripts/check_dead_code.py`가 vulture를 감싸 이 저장소의 결과만 보고하고, ruff는 `tystio`를 first-party로 봅니다(그래서 `tystio.packs._shared` import가 제자리로 정렬되었습니다). 배포 검사(`check_dist.py`)는 코어와 `tystio-packs`의 wheel·sdist를 따로 보고, 코어 wheel만 설치한 환경에 팩도 다른 배포본도 없는지 확인하며, 그 환경의 wheel 크기와 `import tystio.agent.sdk` 시간을 출력합니다. CI `core-alone`(`make test-core-alone`)은 `tystio-packs`를 뺀 환경에서 코어 테스트를 돌립니다.
- 팩이 서드파티 라이브러리를 고르는 기준을 정했습니다(CONTRIBUTING 8.1절). `scripts/test_pack.py`는 팩 extra가 설치하는 모든 배포본의 라이선스가 허용 목록(MIT, BSD, Apache-2.0, ISC, MPL-2.0, PSF-2.0 등)으로 충족되는지 확인하고, 팩 extra의 요구 사항은 `이름>=하한,<상한` 꼴이어야 합니다. 팩 의존성 목록을 그대로 적어 두던 테스트는 이 규칙으로 바뀌어, 팩에 라이브러리를 더할 때 테스트를 고치지 않아도 됩니다.
- `scripts/set_version.py`는 README, `docs/`, 가이드 본문과 홈 화면에 적힌 버전(`tystio-agent==`, `tystio-agent[...]==`, 홈의 `vX.Y.Z`)도 바꾸고, 하나라도 다르면 실패합니다. 가이드 홈이 아직 0.2.0을 안내하던 것을 고쳤습니다.
- `sdk/execution/backend.py`에서 실행 요청·결과·기록과 저장소·백엔드 계약을 비공개 모듈 `sdk/execution/_records.py`로 옮겼습니다. 실행 엔진(`NativeBackend`, `JournaledBackend`)과 바뀌는 이유가 달라서입니다. `backend.py`의 `__all__`과 import 경로는 그대로입니다. `sdk/security/config.py`와 `sdk/execution/context.py`는 한 가지 이유로 함께 바뀌는 코드라 나누지 않았습니다. 간단한 에이전트의 실행 경로를 CONTRIBUTING 1.1.1절에 적었습니다.
- 설계 결정 기록(`docs/adr/`)을 두었습니다. 직접 만드는 프로토콜·파서·범용 엔진, 코어 필수 의존성, 배포 구조를 바꾸는 PR은 ADR을 함께 씁니다(CONTRIBUTING 8.2절). OOXML 리더와 도구 스키마 결정을 소급해 적었습니다. phonenumbers, Presidio, 작은 표준 블록의 파일 구조는 결정을 미룬 평가라 `ROADMAP.md`의 "Open evaluations"에 적었습니다.
- `scripts/check_boundary.py`가 상대 import와 실행 중 import로 경계 규칙을 우회하는 것을 막습니다. 상대 import는 ruff `noqa`와 상관없이 실패이고, `import_module`·`__import__`·`pkgutil.resolve_name`·`importlib.util.find_spec`으로 불러오는 모듈도 층, 팩 의존, 팩 파트, 내부 경로, 팩 테스트 규칙을 똑같이 거칩니다. 전에는 코어가 `tystio.packs`를 문자열로 불러오는지만 봤습니다. 대상을 읽을 수 없는 실행 중 import는 코어·팩·공용 코드에서 실패이며, 코어의 두 곳은 `ALLOWED_RUN_TIME`에 사유와 함께 둡니다(CONTRIBUTING 14.5절).
- 검사 스크립트 9개가 규칙마다 코드, 대상, 실패 조건을 `RULES` 상수에 두고 `--table`로 규칙표를 출력합니다. CONTRIBUTING.ko.md 14절의 표는 그 출력이고, `tests/project/test_project_rule_tables.py`가 문서와 출력, 14.2절 ruff 표와 `pyproject.toml`이 같은지 봅니다. CI는 `ruff_baseline.json`을 `main`과 비교해 기준선에 새 파일이나 규칙이 들어오는 것을 막습니다.
- 규칙표를 코드와 맞추면서 검사가 놓치던 표현을 막았습니다. `check_boundary`는 `@pack.tool`, `pack.tool(f)`, `name=` 없는 등록도 `key_scope='call'`을 요구합니다(전에는 `name=`이 있는 호출만 봄). `check_rules`의 규칙 데이터 모듈은 `datetime`·`decimal`·`tystio`에서만 `from` import하고 import한 이름만 부르며, 첫 문장이 문자열이 아닌 식이거나 연도 폴더 안에 폴더가 있으면 실패합니다(전에는 `open`·`print` 등 몇 이름만 막아 `os.remove`나 하위 폴더 모듈이 빠져나갔음). `check_shape`의 `TYS103`은 모듈·클래스 본문과 데코레이터의 키워드 인자도, `TYS104`는 속성(`x.kind`), 뒤집은 비교(`"a" == x`), `match`의 `case`도 봅니다. `check_style`은 주석을 단 `__all__: list[str] = [...]`도 `__all__`로 인정합니다.
- 저장소 검사 스크립트에서 ruff와 겹치거나 효과가 적은 규칙을 뺐습니다. `check_style`의 주석 형식 검사(`# Why: `만 허용)는 ruff `ERA001`(주석으로 남긴 코드)로, 팩 모듈 크기·폴더 항목 수 경고는 리뷰 기준으로 바뀌었습니다. `check_shape`는 코어의 `TYS101`·`TYS102` 기준선(`scripts/shape_baseline.txt`, `--write-baseline`)을 없애고, `check_style`과 겹치던 `TYS107`(`noqa` 사유)을 뺐습니다. 고유한 불변식을 보는 `check_boundary`, `check_dist`, `check_shared`, `check_rules`, `check_wording`과 `check_naming`(ruff `N`은 대소문자만 봄)은 그대로입니다.
- 직접 만든 파서와 계산을 널리 쓰이는 라이브러리와 비교하는 차등 테스트를 더했습니다. `xlsx`는 openpyxl, `docx`는 python-docx, `pptx`는 python-pptx, `finance`의 NPV·IRR·원리금 균등 상환은 numpy-financial, 도구 인자 스키마는 Pydantic `TypeAdapter`의 JSON Schema(유니온을 펼친 같은 표기로 비교)와, 값 변환은 Pydantic의 strict JSON 모드와 같은 결과를 내는지 Hypothesis로 만든 입력에서 확인합니다. 라이브러리는 dev 그룹에만 있고, 없으면 테스트를 건너뜁니다. 의도한 차이는 각각 테스트로 적었습니다: 병합된 표 셀의 글자를 한 번만 씀(python-docx는 칸마다 반복), 유니온은 맞는 첫 타입을 고름, 데이터클래스는 모르는 필드를 거부함, `Literal[1]`은 `true`를 받지 않음, JSON 모양이 하나가 아닌 타입(`set`, `datetime`, `bytes`, 길이 고정 `tuple`)은 거부함, IRR은 -0.99부터 1000 사이에서만 찾음.
- `hwpx`는 ZIP·XML을 `packs/_shared`의 공용 아카이브 코드(xlsx·docx·pptx와 같은 코드)로 읽습니다. 한도와 오류 메시지는 같고, `hwpx`도 공용 코드를 쓰는 팩(`[tool.tystio] shared = true`)이 되었습니다.
- `ko.number.extract`가 금액 뒤의 수량을 붙여 읽지 않습니다(`50만 3개월` → 50만, 3).
- `kr.identifier.detect`가 법인등록번호로만 유효한 번호를 `corporate`로 알립니다.
- `ko.date.resolve`가 월·일 앞의 연도 말(`재작년`·`지지난해`·`작년`·`지난해`·`올해`·`금년`·`내년`·`명년`·`다음 해`·`후년`·`내후년`·`다다음 해`, 뒤에 `에`·`의`·`에는`·`엔`·`도` 같은 조사 허용)을 읽습니다(`지난해 3월 1일` → 작년 3월 1일). 전에는 연도 말을 무시해 올해 날짜를 내거나(`지난해 3월 1일`, `작년에 3월 1일`) `None`을 냈습니다(`작년 3월 1일`, `내년 3월 1일`). 연도 말 뒤에 다른 말이 붙으면(`작년부터 3월 1일`) `None`입니다.
- `zh`·`ja`의 `number.extract`는 단위 뒤의 어림 말도 봅니다(`三千元左右`, `5年多`, `三千円程度`, `3,000円ぐらい`, `1万人余り`는 `exact=False`). `ko`처럼 수와 어림 말 사이의 단위를 건너뜁니다. `zh`의 `多少`는 어림으로 보지 않습니다.
- `kr`·`cn`·`us`·`jp`의 번호 검증과 `pii` 패턴이 전각 하이픈(`－`)을 하이픈으로, 전화번호는 전각 괄호(`（）`)도 구분자로 읽습니다(`kr.identifier.validate("１２４－８１－００９９８", "business")`, `kr.phone.validate("１５８８－１２３４")`, `cn.phone.validate("０１０－６２３４５６７８")`). `kr`의 주민등록번호 패턴은 하이픈 앞뒤 공백도 받습니다(`900101 - 1234567`).
- 팩 안내 문서가 `3/5`를 `None`으로 적었지만 `ko.date.resolve`는 `3/5`만 있으면 올해 3월 5일로 읽습니다. 문서를 동작에 맞췄습니다(`en`은 여전히 `None`).
- `scripts/new_pack.py`가 제목·요약의 따옴표를 이스케이프하고, 줄바꿈이 있으면 쓰기 전에 거부합니다.
- `finance`의 `npv.calculate`·`irr.calculate`는 결과를 고정소수점 문자열로 냅니다. `zh.number.extract`는 `缔约`·`相约`·`隐约`·`纽约` 뒤의 수를 어림으로 보지 않습니다. `en`의 `date.resolve`가 전각 숫자를 읽습니다.
- `calculate.evaluate`는 `-0`을 돌려주지 않고, `batch.classify`의 `batch_size`와 `ranking.merge`·`context.pack`의 `limit`이 bool과 실수를 거부합니다. 레시피의 `fields`가 대소문자나 공백만 다른 이름을 거부합니다.
- `scripts/new_pack.py --shared`가 `[tool.tystio] shared = true`와 `packs/_shared` 링크를 만듭니다.
- 새 `locale` 팩 `cn`(중국, `tystio-agent[cn]`): 주민 신분증 번호(GB 11643 검증 문자와 생년월일)와 통일사회신용코드(GB 32100)의 `identifier.validate`·`detect`·`mask`, 휴대전화(`1[3-9]`)·유선전화의 `phone.parse`·`format`·`validate`, 우편번호 `postal.validate`, `pii` 패턴과 `profile`. 15자리 옛 신분증 번호는 읽지 않습니다.
- 새 `locale` 팩 `us`(미국, `tystio-agent[us]`): SSN(발급하지 않는 000·666·9xx 지역, 00 그룹, 0000 일련번호)·ITIN·EIN(국세청 접두 번호)의 `identifier.validate`·`detect`·`mask`, NANP 전화번호(N11·N9X 제외)의 `phone.parse`·`format`·`validate`, ZIP·ZIP+4 `postal.validate`, ABA routing 번호(3-7-1 검증 숫자) `routing.validate`, `pii` 패턴과 `profile`.
- 새 `integration` 팩 `ecos`(한국은행 ECOS 시계열·주요 통계·통계표·항목), `kosis`(KOSIS 통계자료와 통계표 검색), `business`(국세청 사업자등록 상태조회·진위확인, 호출 전 검증 숫자 확인)를 더했습니다. 모두 `http.client`로 중재되고 키는 감사 뒤에 붙으며, 값은 `Decimal`입니다.
- 첫 `governance` 팩 `privacy`(`tystio-agent[privacy]`)와 `antimoneylaundering`(`tystio-agent[antimoneylaundering]`)를 더했습니다. `privacy.retention.evaluate`는 기록 종류(전자상거래 기록, 인터넷 로그, 세무·상업장부, 서비스 계정)별 기산일로 보존(`retain`), 파기(`destroy`), 보존 가능(`may_retain`)과 마지막 날을 판정하고, `antimoneylaundering`은 고액 현금거래 보고(1거래일 지급·영수 각각 합산 1천만원 이상), 의심거래보고 사유와 기한(지체 없이), 고객확인 대상을 판정합니다. 결과는 적용한 규칙 id와 근거 조문을 담고, `RetentionVerifier`·`CurrencyVerifier`가 다시 계산합니다. 규칙 데이터는 `_rules/y2026/`에 두고 `scripts/check_rules.py`(`make lint`)가 데이터만 담는지, 조문을 적었는지, 규칙 id마다 테스트가 있는지 검사합니다.
- 새 `format` 팩 `pdf`(`tystio-agent[pdf]`, pypdf 기반): 페이지별 `text.extract`(범위, 단 배치), `metadata.extract`(날짜는 `datetime`), `form.extract`(AcroForm 필드의 종류와 값), `outline.extract`(책갈피), `document.parse`용 `PdfParser`. 암호화된 PDF는 암호가 있어야 열고, 크기·페이지·풀어낸 스트림·텍스트 길이에 상한을 두며 손상된 입력은 `ValueError`입니다.
- 첫 `protocol` 팩 `iso20022`(`tystio-agent[iso20022]`)를 더했습니다. pain.001·pacs.008·camt.053·pain.002를 네임스페이스로 버전을 가려 읽고(지원하지 않는 버전은 거부), pain.001을 03·09 버전으로 씁니다. IBAN·BIC·LEI·ISO 4217 소수 자릿수 검증, `NbOfTxs`·`CtrlSum` 대조(`totals.reconcile`, `TotalsVerifier`)를 제공하고, XML은 DOCTYPE·엔티티를 거부하며 크기·요소 수·깊이에 상한을 둡니다.
- `iso20022`의 `initiation.encode`는 XML 1.0이 허용하지 않는 문자(제어 문자 `\x01`, 짝 없는 서로게이트 `\ud800`, `\ufffe` 등)가 든 텍스트를 요소 이름을 밝힌 `ValueError`로 거부합니다. 전에는 자기 파서가 다시 읽지 못하는 XML을 썼습니다. 03 버전은 그 스키마의 `BICIdentifier` 형식(`[A-Z]{6}[A-Z2-9][A-NP-Z0-9]`와 선택적 지점 코드)에 맞지 않는 BIC(`DEUTDE01`, `1234DEFF`)를 거부합니다. `CtrlSum`·`OrgnlCtrlSum`은 스키마의 DecimalNumber(최대 18자리, 소수점 아래 17자리, 앞뒤 0은 세지 않음)로 읽고 씁니다. 전에는 금액 형식(소수점 아래 5자리)으로 읽어 `10.000000`을 거부했습니다.
- `privacy`에 역외거래 장부 및 증거서류(`offshore_tax_book`, 7년, 국세기본법 제85조의3제2항)와 통신사실확인자료(`telecom_record` 12개월, `local_call_record` 시외·시내전화 6개월, 통신비밀보호법 시행령 제41조제2항제1호)를 더했습니다. 통신사실확인자료 기간(인터넷 로그 3개월 포함)은 최소 기간이며 전기통신사업자에게만 적용된다고 규칙과 도구 설명에 적었습니다. 전자상거래 기록은 `전자상거래법 제6조제1항·제3항`을 인용합니다.
- `privacy`의 1년 미이용자 규칙은 `구 개인정보 보호법(2023. 3. 14. 법률 제19234호로 개정되기 전의 것) 제39조의6`을 인용하고, 그 규칙이 분리 저장·관리도 허용했으므로 그 규칙만으로 끝나는 경우 `destroy` 대신 새 값 `destroy_or_separate`(`Obligation.DESTROY_OR_SEPARATE`)를 냅니다. 처리 목적이 끝났으면 전처럼 `destroy`입니다.
- `antimoneylaundering`의 고액 현금거래 합계에 보고 기한 `due`(거래일 다음 날부터 30일, 특정금융정보법 제4조의2제1항)를 더했습니다. 토요일·공휴일이어도 미루지 않으므로 법정 기한보다 늦지 않습니다. `CurrencyVerifier`도 `due`를 다시 계산합니다.
- `antimoneylaundering`의 `currency.evaluate`는 원화가 아닌 현금을 거부하지 않고 합산에서 빼 `excluded`(거래와 사유 `foreign_currency_cash`)에 담습니다. 법은 외국통화를 현금에서 제외하므로 원화로 환산해 넘기면 안 됩니다. 고객 키는 NFKC로 정규화하고 앞뒤 공백을 지우며 안쪽 공백을 하나로 줄여 읽고(`"A "`와 `"A"`는 같은 고객), 제어 문자와 보이지 않는 문자는 거부합니다. 고객 키는 실명번호에서 만든 식별자여야 합니다.
- `privacy`와 `antimoneylaundering`의 모듈 설명, 도구 설명, README, `docs/packs*.md`에 판단을 돕는 도구이며 법률 자문이 아니라는 안내를 적었습니다.
- 일본어 팩 `ja`와 일본 팩 `jp`를 더했습니다(`tystio-agent[ja,jp]`). `ja`는 한자·大字·전각 숫자(`1億2000万`, `壱万弐千`)를 읽는 `number.parse`·`number.extract`, 어림 표현(`約1年`)과 시간 단위를 `ValueError`로 거부하는 `period.parse`, UCUM 단위의 `quantity.parse`(`キロ`·`ミリ`만 쓴 단위는 거부), 연호(明治–令和, 元年, `R6.4.1`)를 읽는 `date.resolve` 규칙, 떨어진 탁점을 붙이는(`ウ゛` → `ヴ`) `text.STEPS`와 Profile을 줍니다. `jp`는 個人番号·法人番号의 검사 숫자를 보는 `identifier.validate`·`detect`·`mask`, 전화번호를 E.164로 주는 `phone.validate`·`parse`·`format`, 우편번호 `postal.validate`·`detect`, `pii` 패턴과 Profile을 줍니다.
- Office Open XML 포맷 팩 `xlsx`, `docx`, `pptx`를 더했습니다. 표준 라이브러리만 쓰고, `packs/_shared`의 압축·XML 읽기(`hwpx`와 같은 크기·항목·요소 상한, DOCTYPE 거부)를 함께 씁니다. `xlsx`는 시트와 셀 값(공유·인라인 문자열, `Decimal` 수, 불리언, 오류, 1900·1904 날짜 체계의 날짜, 병합 범위, 저장된 수식 값과 선택적 수식 텍스트)과 시트별 표를, `docx`는 본문의 문단(스타일, 제목 수준, 목록 수준)과 표를, `pptx`는 슬라이드별 제목·텍스트 틀·표와 선택적 발표자 메모를 읽습니다. 각 팩의 `XlsxParser`·`DocxParser`·`PptxParser`는 `document.parse`의 Provider로 시트·구역은 새 페이지에서 시작해 읽고 슬라이드 하나는 한 페이지로 읽으며, 매크로는 실행하지 않습니다.
- `DocxParser`·`HwpxParser`·`XlsxParser`는 100,000자를 넘는 구역·시트를 거부하지 않고, 한도 안에서 가장 늦은 줄 끝(없으면 100,000자 자리)에서 잘라 다음 페이지로 잇습니다. 페이지 번호는 문서 전체에서 이어지고, 100페이지를 넘어야 하는 문서는 `pages: more than 100, the page limit` 오류입니다.
- `xlsx`는 값이 빈 `<v></v>`(openpyxl이 수식마다 쓰는 형태)를 값 없음(`None`)으로 읽고, `formulas=True`면 수식은 그대로 둡니다. 전에는 통합 문서 전체가 `'' is not a number`로 실패했습니다. 날짜 일련번호는 Excel처럼 밀리초로 반올림해 `45292.52083333334`가 `12:30:00.000001`이 아니라 `12:30:00`입니다.
- `docs/packs.md`·`docs/packs.ko.md`의 상한을 바로잡았습니다. PDF의 32 MiB·2,000페이지는 팩의 함수와 도구의 상한이고 `document.parse`는 원본 4 MiB·100페이지·페이지당 100,000자입니다. `hwpx`·`xlsx`·`docx`·`pptx`의 압축 파일 상한(32 MiB, 항목 4,096개, 부분 16 MiB, 풀어낸 전체 64 MiB, XML 요소 500,000개)을 적고, `pptx` 발표자 노트는 `notes=True`(도구는 늘)일 때 읽는다고 고쳤습니다.
- 통합 그룹 밖의 팩은 `key_scope='call'`을 선언하고 파일·네트워크·프로세스 모듈을 import하지 않습니다(`check_boundary`가 검사). 팩 테스트는 팩 코드의 그런 접근을 거부하는 audit hook 아래에서 돕니다.
- 표준 블록의 역할·모듈·이름을 `blocks/standard.py` 표 하나에 적었습니다. 팩 로더는 이 표로 예약된 이름을 확인해 블록 모듈을 90여 개 대신 3개만 불러오고, `blocks/catalog.py`도 같은 표로 블록을 불러오며 역할이 다른 항목을 거부합니다.
- 순수 팩의 I/O 검사를 닫힌 목록으로 바꿨습니다. 팩 테스트의 가드는 허용 목록(`ALLOWED_EVENTS`)에 없는 감사 이벤트를 모두 거부하고, 팩이 시작한 스레드 안의 이벤트도 팩의 것으로 봅니다. `check_boundary.py`는 순수 팩이 `PURE_STDLIB`의 표준 라이브러리, `tystio`, 자기 extra의 의존성만 import하게 하고 내장 `open`을 쓰지 못하게 합니다. 전에는 두 검사가 각자 차단 목록을 들고 있어 함께 빈 곳(`posix.remove` 등)으로 파일을 지울 수 있었습니다.
- `ja`·`zh`·`en`의 `number.extract`는 `数百`·`几千万`·`上百`·`several hundred` 같은 어림수를 읽지 않습니다. 전에는 정확한 100 등으로 읽었습니다. 단어 끝의 `数`·`上`(`人数百人`, `加上百元`) 뒤의 수는 그대로 읽습니다.
- `ja`는 수 뒤의 `強`·`弱`를 어림으로 봅니다(`震度5弱`은 정확한 값).
- `xlsx`는 공유 수식을 셀마다 상대 참조를 옮겨 돌려줍니다.
- `docx`는 루비의 본문(`w:rubyBase`)을 읽고 읽는 법(`w:rt`)은 건너뜁니다.
- 말뭉치에 틀린 결과로 기록해 두었던(`known_wrong`) 수 읽기 14건을 고쳤습니다. `ko`는 `영하 10도`를 -10으로, `세 시`·`두 시간`·`백 년`을 고유어·한자어 단위에 맞게 읽고, `1만 몇천 원`·`3억 수천만 원`처럼 뒤에 어림이 붙은 수는 읽지 않습니다. `zh`는 `零下10度`를 -10으로 읽고 `3亿几千万元`의 어림을 거부하며 `茶几`의 `几`는 수로 보지 않습니다. `en`은 `two dozen`(24), `forty-odd`, `some`(어림)을 읽고, `ja`·`zh`의 양 읽기는 수 읽기와 같은 어림 접미사(`余り`, `あまり`, `多`, `余`)를 씁니다. 말뭉치의 `known_wrong` 칸과 그 처리는 없앴고, 말뭉치에는 올바른 결과만 둡니다.

### 기여 환경

- `guide/generator/check_sources.py`가 가이드 본문과 예제의 `from tystio.agent... import`가 Public이나 Extension 모듈을 가리키는지도 확인합니다. Internal 모듈을 안내하면 `make test-docs`와 `guide` 워크플로가 실패합니다.
- `make mutation` 대상(`kernel/digest.py`, `values.py`, `checks.py`, `text.py`)에서 살아남는 변이가 없습니다. 결과가 같은 변이를 만들던 군더더기 분기(`converted`의 빠른 경로, `declared_member`의 `bool` 분기)를 없애고, 의미가 같은 인자 값(`ensure_ascii=False` 등)에는 `# pragma: no mutate`를 달았습니다. 같은 프로세스에서 두 번 돌면 실패하던 시험(`test_core_journal_capabilities.py`가 저널 인스턴스를 매개변수로 공유함)을 고쳤습니다.
- pytest가 `ResourceWarning`과 `PytestUnraisableExceptionWarning`을 오류로 올립니다. 시험이 닫지 않은 런타임·파일·소켓·이벤트 루프를 남기면 실패합니다.
- 저장소는 코어와 `packs/`(`tystio-packs`)를 멤버로 둔 uv 작업 공간입니다. `make build`는 두 배포본을 함께 빌드하고(`uv build --all-packages`), `scripts/set_version.py`는 두 버전과 서로를 고정한 요구사항을 함께 바꾸며, `scripts/new_pack.py`는 팩을 `packs/pyproject.toml`과 코어 extra에 함께 등록합니다. 배포 작업(`publish.yml`)은 두 배포본의 wheel·sdist 네 파일을 올리므로, 릴리스 전에 PyPI·TestPyPI의 `tystio-packs` 프로젝트에 trusted publisher를 등록해야 합니다.
- `guide/generator/check_sources.py`가 이전 안내(`migration.html`)의 '옮긴 import 경로' 표에 적은 새 모듈과 이름이 실제 공개 이름(`__all__`)인지 두 언어 모두 확인합니다.
- 감사 싱크 공용 계약 시험(`tests/audit_contract.py`)을 더했습니다. `JsonlAuditSink`, `SqliteAuditSink`, `OutboxAuditSink`, `AsyncJsonlAuditSink`, `AsyncSqliteAuditSink`가 같은 시험을 통과합니다: 쓴 순서대로 같은 이벤트가 읽히고, 묶음 쓰기는 하나씩 쓴 것과 같으며, 쓰지 못하면 `AuditUnavailable`입니다. 효과 저널은 이미 `tests/journal_contract.py`를 메모리·파일·Postgres 저널에 돌립니다.
- 고친 결함이 같은 이유로 돌아오지 않게 `scripts/check_structure.py`(`make lint`)를 더했습니다. 다른 모듈의 `_` 이름 읽기(`STR101`, 허용은 `FRIENDS`에 이유와 함께), 바뀌는 모듈 상태와 `global`(`STR102`), 코드를 나누지 않는 동기·비동기 메서드 짝(`STR103`), 겹치는 공개 클래스 이름(`STR104`), 시험의 벽시계 대기(`STR105`)를 막습니다. 시험은 `tests/waiting.py`의 `park`·`until`·`run_ready_tasks`로 기다리고, 벽시계로 기다리던 시험 33곳을 이벤트 대기로 바꿨습니다. `STR101`은 읽는 대상이 클래스로 주석된 매개변수면 그 클래스를 정의한 모듈을 주인으로 보므로, 읽는 모듈이 같은 `_` 이름을 가져도 놓치지 않습니다. `devtools`와 `cli`는 `Runtime.inventory()`·`replay_through()`만 써서 `FRIENDS`에서 빠졌습니다. `tests/project/test_project_blank_names.py`는 문자열이 아닌 인자를 함께 받는 공개 생성자도 견본 값으로 만들어 빈 이름을 넣어 보고, 빈 값을 받는 필드와 견본을 만들 수 없는 클래스는 이유와 함께 적어야 합니다. `STR106`은 한 모듈이 내보내는 공개 함수 이름을 다른 모듈이 또 정의하면 실패합니다. 이에 맞춰 `sdk.errors.certainty_of_state`(상태를 확실성으로)는 `recorded_certainty`로, `devtools.checks.evaluate`는 `evaluate_posture`로, `core.runs.forking.track`은 `track_across_fork`로 바꿨습니다. `chunk`와 `extract_document`가 따로 갖던 문서 id 결정은 하나로 합쳐, `extract_document`도 빈 `document_id`를 거부합니다. 시험의 벽시계 대기를 더 줄여 `REAL_TIME_TESTS`에는 진짜 스레드, 데이터베이스 잠금, 마감 시간을 시험하는 12개 파일만 남았고, 목록의 파일에 벽시계 대기가 더 없으면 `STR105`가 목록에서 빼라고 실패합니다.
- `Context`의 상태 접근기 모듈 `sdk/execution/_internals.py`와 그 시험 `test_project_context_state.py`를 없앴습니다. SDK 내부 모듈은 `Context`·`Runtime`의 `_` 속성을 `frame_of`·`derived`·`services_of` 밖에서 읽지 않으므로, 이를 따로 검사하던 `test_sdk_runtime_state_ownership.py`도 지우고 `STR101`에 맡겼습니다. 런타임이 실행에 주는 부품과 상태(실행 열기·종료, 영수증, 레이블, 효과·중재, 설정값, 런타임 닫기)는 `RuntimeServices`(`sdk/execution/services.py`)가, 한 컨텍스트의 실행·호출·범위 값과 감사·파생 동작은 `Frame`(`sdk/execution/frame.py`)이 가집니다. `Runtime`과 `Context`는 각각 이 객체 하나만 들고, 내부 함수는 `Frame`을 받습니다. 공개 판단(`ctx.release`)도 `sdk/execution/receipts.py`의 `decide_release`가 하고, 영수증 만료·대체·누락 판정은 `sdk/release/verification.py`에서 `receipts.py`로 옮겨 `release`↔`execution` 순환을 없앴습니다. `FRIENDS`는 `Context`·`Runtime` 항목 23개가 2개로 줄었고, `sdk/profile.py`의 `_configured`를 `runtime.py`로 옮겨 그 항목도 없앴습니다.
- 다음 오류와 경고의 앞 경로가 바뀌었습니다. 닫힌 런타임에서 실행을 열 때, 영수증·레이블을 쓰지 않는 런타임에서 발급할 때, SECURE에서 `result_observers`를 줄 때, `require_released_returns`·`allow_agent_cycles`가 bool이 아닐 때, 멈춘 프로세스가 남긴 효과를 복구할 때는 `sdk/execution/services.py`입니다. 결과 관찰자 실패 경고는 `sdk/execution/frame.py`입니다. `EffectAuditWriteFailed`의 메시지 앞 경로는 `sdk/execution/unaudited.py`입니다.
- `tystio-viewer`는 `ext/viewer.py` 한 곳에서만 import합니다. 다른 모듈은 그 모듈에서 이름을 가져오고, 설치 안내 문구는 `install_hint`로 통일했습니다.
- `examples/`에 혼자 실행되는 예제 여섯 개(첫 실행, 기존 에이전트 답 검증, 근거 없는 답 보류, 도구 실행 통제, 불확실한 결제 복구, `App` 없이 `Runtime`으로 중재)와 영어·한국어 안내를 두었습니다. `tests/project/test_project_examples.py`가 예제를 실행해 안내의 출력과 비교합니다. 기존 답 검증 예제는 출처를 증거로 넘겨 공개·차단·판단 불가 보류를 보여 주고, 게이트가 전달 전의 일은 통제하지 않는다는 것도 출력합니다.
- `tests/sdk/test_sdk_lost_response.py`는 결제가 반영된 뒤 응답이 끊긴 경우를 재현합니다. 단순 재시도는 두 번 결제하고, 같은 `effect_id`는 한 번만 실행한 뒤 `unknown`으로 남겨 운영자 확인을 기다리며, `idempotent_key` 재시도는 제공자가 같은 키를 걸러 낼 때만 한 번 결제합니다. 저널만으로는 임의의 제공자 호출을 정확히 한 번 실행할 수 없다는 한계를 시험으로 고정합니다.
- `examples/browser/`에 브라우저 예제 두 개(항공 지연 보상, 연말정산 공제 찾기)를 두었습니다. 방문자 자신의 Claude 계정이나 규칙 엔진이 답하고 송출 게이트가 규정 데이터로 다시 계산합니다. `scripts/build_browser_examples.py`가 이 릴리스의 Tystio 소스, manifest, 뷰어로 페이지 파일을 만들고, `tests/project/test_project_browser_examples.py`가 두 앱과 시연 스위치를 확인합니다. 예제마다 한국어·영어 README가 있어 실행 페이지 링크와 검사 항목, 시연 결과를 적었고, 각 페이지에서 GitHub의 예제 코드로 갈 수 있습니다. 예제는 wheel에 들어가지 않습니다.
- 공개 API 등급(Public, Extension, Experimental, Internal, Deprecated), 0.x 버전 규칙, 지원 중단 절차, 1.0 조건을 `docs/api-stability.md`·`docs/api-stability.ko.md`에 적었습니다.
- 연동별 extra 버전 범위, 진입점, 중재하는 것과 하지 않는 것을 `docs/integrations.md`·`docs/integrations.ko.md`에 표로 적었습니다.
- `make setup`, `make test-core`, `make test-sdk`, `make test-pack PACK=<팩>`, `make test-docs`를 더했습니다.
- 전체 기여 규칙을 `CONTRIBUTING.ko.md`로 옮기고, `CONTRIBUTING.md`에 처음 기여하는 사람을 위한 영어 안내(개발 환경, 특정 테스트 실행, 영역별 검사, 검사 실패 해결, 먼저 논의할 변경)를 두었습니다.
- `SECURITY.md`(비공개 신고 경로와 처리 기한), `CODE_OF_CONDUCT.md`(Contributor Covenant 2.1), `SUPPORT.md`, `GOVERNANCE.md`, `ROADMAP.md`, Issue·PR 템플릿을 더했습니다.
- `CONTRIBUTING.ko.md` 맨 앞에 16개 상위 원칙(구조·상태·계약·변경)과 규칙을 더하거나 바꾸는 기준을 두고, 원칙마다 강제 수단을 적었습니다. 변경의 폐쇄성, 동적 속성 접근, 설정과 플래그, 영속 형식, 상태 스냅샷, 자원 생명주기, 캐시와 판정 근거 규칙을 더했습니다. 함수 길이·인자 수·튜플 길이·숫자 리터럴은 리뷰 신호로 바꾸고, 오류 테스트는 오류 계약에 따라, `float` 수치 계산은 허용 오차로 비교하도록 했습니다.
- `check_shape`의 `TYS103`은 함수 본문의 모든 숫자(0, 1, 2, 10, 100 밖) 대신, 이름이 정책을 뜻하는 매개변수 기본값과 키워드 인자(`retries=3`, `timeout=30`)의 숫자만 막습니다. `TYS102`는 팩 공개 함수가 종류가 다른 값 3개 이상을 튜플로 돌려줄 때만 막고, 같은 모듈의 타입 별칭을 풀어서 봅니다(`tuple[int, int, int]`은 통과, 별칭으로 감싼 `tuple[str, int, bool]`은 실패). 안쪽 함수의 위반을 바깥 함수에서 한 번 더 보고하던 문제를 고쳤습니다.
- 코어의 `PLR0917`·`FBT001` 파일별 기준선을 없앴습니다. 코어의 모든 파일이 두 규칙을 바로 지키고, 기준선 기록(`ruff_baseline.json`)과 그 시험도 지웠습니다.

## 0.3.0 - 배포하지 않음

0.3.0은 태그를 달거나 PyPI에 올리지 않았고, 이 절의 변경은 0.4.0과 함께 배포됩니다. 2026-12-09에 개발을 마친 버전입니다.

호환되지 않는 변경이 있어 마이너 버전을 올렸습니다(0.x에서는 마이너 버전이 호환을 깨는 변경을 담습니다). 옮길 곳은 아래 "호환되지 않는 변경" 표에 모았고, 공개 이름과 시그니처는 `tests/project/public_surface.json`이 고정합니다.

### 모델·외부 호출 분리와 정리

- 외부 서비스 호출을 모델 호출과 나눠 기록합니다. `OperationKind.SERVICE_CALL`(`service_call`)을 더했고, 두 종류 모두 레이블 검사에서는 데이터를 밖으로 내보내는 호출(disclosure)로 봅니다. dart 팩의 OpenDART 호출은 이제 `service_call:dart.http`로 기록됩니다.
- 공개 경로의 HTTP 클라이언트는 `motif.agent.bridge.http.client(ctx, provider)`, Anthropic SDK 클라이언트는 `motif.agent.bridge.anthropic.anthropic_client(ctx, provider=...)`입니다. `Context`는 벤더를 모르게 되어 `sdk`에서 `app`으로 가던 위층 import 예외가 사라졌습니다.
- `motif-agent trace --audit`의 `json`·`mermaid` 출력도 span 형식입니다. span 파일에서 읽을 때와 같은 구조이고, 보고 모드로 기록된 공개 결정은 `enforced=false`로 표시됩니다(OTel span 속성 `motif.enforced`에도 남습니다).
- `motif-agent run --json`의 `output`은 `json_value`로 바꿉니다. 날짜는 ISO 형식, Enum은 값, dataclass는 객체입니다.
- 공통 입력 검사를 `motif.agent.core.checks`(`is_count`, `require_count`, `require_text`, `require_flag`) 하나로 모았습니다. 개수 인자에 `True`나 문자열을 넘기면 이제 `ValueError`입니다(전에는 `True`가 1로 통과했습니다).
- 현재 시각은 `core/runs/clock.wall_clock` 한 곳에서만 읽습니다. 정규화 JSON 바이트(`core/digest.canonical_bytes`), HMAC(`core/signing.hmac_tag`, `hmac_matches`), 설치 안내(`sdk/errors.install_hint`), Future 처리(`core/runs/offload.consume_outcome`, `settle`), 브리지 응답 봉투(`bridge/contract.encoded_reply`, `reply_body`)도 한 곳으로 모았습니다. Verifier는 `json.loads(subject.content)` 대신 `subject.value`를 씁니다.
- `motif.agent` 안의 층에서 `contracts`가 `core` 위(`sdk`와 같은 층)로 옮겨, `core/checks.py`를 함께 씁니다.
- 팩 그룹을 고르는 순서에 `governance`를 더하고, `integration`을 파일·메시지 구조보다 먼저 묻습니다. `format`(저장되는 파일)과 `protocol`(주고받는 메시지)의 기준과 예를 적었습니다.
- 명사 블록 예외 `guardrail`은 사유와 함께 `scripts/check_naming.py`의 `NOUN_BLOCKS`에 둡니다.

- JSON은 `motif.agent.core.digest` 하나로 읽습니다. `strict_json`은 중복 키, NaN·Infinity, 256단을 넘는 중첩을 `JsonRefused`(`ValueError`)로 거부하고, 저장 파일·감사 로그·녹화·CLI 입력·브리지 요청·dart 응답이 모두 이것을 씁니다. `json_copy`, `canonical_json`도 이 모듈에 있습니다. `scripts/check_style.py`가 이 모듈 밖의 `json.loads`·`JSONDecoder`·`.json()`을 막습니다.
- 팩끼리 함께 쓰는 코드를 `packs/_shared/`에 한 벌만 둡니다(날짜 계산, 정규식 조각, 전각 숫자 접기). `[tool.motif] shared = true`인 팩(ko, en, zh, kr)에 링크로 들어가고, 배포본에는 팩마다 실제 파일로 들어갑니다. `scripts/check_shared.py`(`make lint`)가 링크를 검사합니다. ko·en·zh의 중복 날짜 함수를 지웠습니다.
- 팩은 전각 숫자(`３억`, `０１０-…`)를 ASCII로 접어 읽고, 다른 문자 체계의 숫자(`٣억`)는 읽지 않습니다. 팩 정규식의 `\d`를 `[0-9]`로 바꿨고, `scripts/check_style.py`가 팩의 `\d`를 막습니다.
- `pii.mask`가 전각이나 다른 문자 체계의 숫자로 쓴 전화번호·주민등록번호도 가립니다. 전에는 `０１０-１２３４-５６７８`이 그대로 남았습니다.
- 코어에도 구조 검사를 켰습니다: 복잡도(`C90`, `PLR0912`), bool 기본값 위치 인자(`FBT002`), 쓰이지 않는 `noqa`(`RUF100`), 문자열 상태·루프 상태·분기 사슬·숫자 이름 규칙(`MOT104`–`MOT106`, `MOT108`), 변경 가능한 상수 금지. 걸린 코드는 고쳤습니다(라우팅 인자 검사, 서명 경로 검사, 재생 가드, 권한 판정, OTel 속성, 실행 추적 상태를 작은 함수로 나눔, 모듈 상수 24개를 읽기 전용으로). `PLR0917`, `FBT001`, `MOT101`, `MOT102`는 기존 위반을 기준선으로 두고 새 위반만 막습니다.
- `json_value`를 `motif.agent.core.values`로 옮겨 계약·팩·블록이 함께 씁니다. 필드를 그대로 옮기던 `to_dict()` 11개(`ParsedNumber`, `ParsedQuantity`, `ParsedDate`, `Money`, `Validation`, kr `Identifier`, finance `Installment`·`Schedule`·`Repayment`·`Interest`, dart `Account`)를 지웠습니다. 결과 JSON은 같습니다.
- 공개 타입을 좁혔습니다. `App(mode=...)`는 `Mode`(`"enforce"`, `"report"`) 타입입니다. 중재의 내장 거부 사유는 `RefusalReason`(`motif.agent.core.mediation.reasons`) StrEnum이고 값은 그대로입니다. 감사 `decision`은 판정·공개·승인·효과 상태 Enum과 `Outcome`(`completed`, `consumed`)만 받고, 기록되는 문자열은 같습니다.
- `ExecutionResult`는 상태에 맞는 필드만 가집니다: `completed`는 `error`가 없고, 나머지는 `error`로 이유를 적으며, `failed`·`interrupted`는 `output`이 없습니다. `review_required`는 출력과 이유를 함께 가질 수 있어 클래스를 나누지 않고 생성 시 검사합니다.
- Claude Agent 도구의 입력 스키마를 구조화 출력과 같은 `motif.agent.sdk.schema.parameters_schema`로 만듭니다(전에는 TypedDict). `Optional`은 `null`을 허용하고, `Decimal`·날짜·Enum·dataclass 인자도 정확한 스키마를 얻습니다. `Annotated[T, "설명"]`은 `description`이 됩니다.
- dart `statement.parse`·`fetch`의 `division`은 `Division`(`"CFS"`, `"OFS"`) 타입입니다.
- 언어·지역 팩(ko, en, zh, kr)의 입력 길이 상한을 하나로 맞췄습니다(`packs/_shared/code/limits.py`). 값 하나를 읽는 `parse`·`resolve`·`validate`는 256자, 텍스트를 훑는 `extract`·`detect`와 `hangul`·`text` 변환은 1,000,000자입니다. 전에는 ko 숫자·기간 100자, zh 날짜 64자, en 날짜 256자였고 나머지는 상한이 없었습니다. ko에 적대적 입력 시간 테스트를 더했습니다.
- `MOT106`(긴 분기 사슬)이 `x.get("키")`와 `"키" in x`로 시험하는 사슬도 잡습니다. 이 형태로 검사를 피하던 en·zh 날짜 읽기를 ko와 같은 `READERS` 함수 표로 바꿨습니다(결과는 같음). `SUBJECT_LIMIT`은 바꿀 수 있는 기본값이라 `DEFAULT_SUBJECT_LIMIT`으로 이름을 바꿨습니다.
- 같은 일을 하던 코드를 한 곳으로 모았습니다: 소유자 전용 파일 추가 쓰기(`ext/fileio.append_owned`: 감사 JSONL, OTel span 파일, outbox 격리 파일), 이벤트 루프별 semaphore·lock(`core/runs/loops.PerLoop`), 말줄임(`core/text.shortened`), 업스트림 주소 검사(`bridge/transport.bare_origin`), 병렬 실행의 실패 메모. span 파일은 쓰다 실패하면 원래 크기로 되돌립니다. outbox 격리 파일이 그룹·기타 사용자에게 열려 있으면 0600으로 바로잡고 씁니다(전송은 멈추지 않음). 감사 정책 변경 lock은 여러 스레드에서 처음 만들 때도 하나만 생깁니다.
- 업스트림·origin 주소 오류 메시지가 주소를 되풀이하지 않습니다. 전에는 `https://user:secret@…` 같은 주소의 비밀번호가 `MediatedHttp(origins=…)` 오류에 그대로 나왔습니다.
- 오류 메시지에 자기 경로를 문자열로 쓰던 104개 모듈이 `MODULE` 상수를 씁니다(메시지는 같음). `scripts/check_style.py`가 자기 경로를 문자열로 직접 쓰는 것을 막습니다.
- `scripts/new_pack.py`가 기존 팩과 같은 모양을 만듭니다: 테스트 파일은 `test_<팩>_tools.py`이고 선언 전체를 검사하며, 설명과 README 첫 줄은 `<title> <그룹> pack for motif-agent: <summary>`입니다(`--title`, `--summary`; `--description`은 없어짐). `locale` 팩은 `--languages`로 쓰는 언어를 적어야 합니다.
- finance의 두 예외를 규칙 옆에 사유와 함께 적었습니다: Verifier는 출력 JSON의 소수(`float`)를 받아 곧바로 `Decimal`로 바꾸고, 할인율·수익률은 음수 금리 때문에 -1보다 크면 받습니다.
- 식별자(run·operation·event·브리지 요청)는 `motif.agent.core.runs.ids.new_id` 한 곳에서 만들고, `ids_from(CountingIds(prefix="op-"))`로 테스트나 재현 실행에서 고정할 수 있습니다. 비밀 토큰은 그대로 `secrets`로 만듭니다. `App.run`의 기본 run_id는 이제 대시 없는 32자 16진수입니다. `scripts/check_style.py`가 그 밖의 `uuid4` 호출을 막습니다.
- 테스트 도구를 더했습니다: `hypothesis` 속성 테스트(JSON 왕복, 청크 범위, ko 숫자 읽기, 상환표 합계), 추적 출력 골든 파일(`tests/golden/`, `MOTIF_UPDATE_GOLDEN=1`), CI 밖의 돌연변이 테스트 `make mutation`(`mutmut`, 코어 JSON·값·검사 모듈). 팩 테스트 환경에도 `hypothesis`가 설치됩니다.
- CI를 넓혔습니다: 팩 격리 테스트와 Postgres 테스트가 Python 3.12·3.13·3.14에서 돌고, `audit` 작업이 잠긴 의존성 전체를 `pip-audit`로 검사하며, `bench` 작업(`make bench`)이 검증 벤치마크를 빠른 모드로 돌립니다. 벤치마크는 잘못 공개·차단하거나 작업이 남으면 실패합니다. `make test`는 가장 느린 테스트 10개를 보여 줍니다.
- 팩 검사(`check_style`, `check_shape`, `vulture`)가 이제 `packs/_shared/code`도 봅니다. 전에는 링크를 따라가지 않아 공용 코드가 이 검사들을 거치지 않았습니다(지금 코드는 모두 통과).
- 죽은 코드 검사 `vulture`가 `make lint`에 들어갔습니다. 아무도 부르지 않던 `Kernel.remove_adapter`, `VerifiedStream.buffered_bytes`, `EffectOutcome.succeeded`, `ManagedEffect.executor_id`를 지웠고, 테스트가 없던 `ctx.read_signed`(서명된 레이블 읽기)에 테스트를 붙였습니다.
- `to_dict` 삭제 뒤 쓰이지 않던 dart `statement._amount_text`를 지웠습니다(팩 커버리지 100%가 깨져 있었습니다).
- 도구·어댑터 결과를 정밀도 손실 없이 읽는 함수는 `core.digest.exact_json`입니다. 0.2.0에서 공개되지 않았던 `json_value_of`의 새 이름으로, 값을 JSON으로 바꾸는 `core.values.json_value`와 헷갈리지 않게 했습니다.
- 반올림 규칙: 법·규정·표준이 정한 방식이 있으면 그것을 따르고, 없을 때만 `ROUND_HALF_UP`을 씁니다(CONTRIBUTING 4절, 9.3절).
- 코어의 `noqa` 53개(대부분 `except Exception`)에 사유를 적었고, `scripts/check_style.py`가 코어와 팩 모두에서 사유 없는 `noqa`를 막습니다.
- 프록시 예외(NO_PROXY)는 표준 `urllib.request.proxy_bypass`로 판정하고, 표준이 읽지 않는 `*.도메인`, CIDR, IP 주소만 더 봅니다. `[::1]` 같은 IPv6 항목이 맞지 않던 문제를 고쳤습니다. 포트를 붙인 항목은 표준과 같이 포트 없는 호스트에 맞지 않습니다.

**호환되지 않는 변경**

| 이전 | 이후 |
|---|---|
| `app.provider(name, origins=[...])` | `kind="model"` 또는 `kind="service"`를 반드시 적음. `MediatedHttp(..., kind=...)`도 같음 |
| `ctx.http(provider)`, `app.http(name).client(ctx)` | `from motif.agent.bridge import http`; `http.client(ctx, provider)` |
| `ctx.anthropic(...)` | `anthropic_client(ctx, ...)` (`motif.agent.bridge.anthropic`) |
| `motif.agent.app.http` | `motif.agent.bridge.http` |
| `motif.agent.sdk.basic` | 삭제. 같은 이름을 `motif.agent.sdk`에서 가져옴 |
| `sdk.naming.encode_name`, `decode_name` | `encode`, `decode`. `split_name`, `join_name`, `require_part`, `require_verb`는 공개 목록에서 뺌 |
| 인자 세 개짜리 Verifier를 `mediated` 없이 등록(경고 후 허용) | `VerifierSignatureError`. `mediated=True`를 적음 |
| 경로 없는 녹화(format 1), `Replayer(legacy_route=...)` | 읽지 않음(`RecordingCorrupt`). 다시 녹화. `store`·`find`는 `route`, `store`는 `occurrence`를 반드시 받음 |
| `sdk.execution.runtime.wall_clock` | `core.runs.clock.wall_clock`(`motif.agent.sdk`에서도 그대로 가져올 수 있음) |
| `trace --audit --format json`의 `operations`·`events_without_operation` | span 형식의 `spans`·`orphans` |
| `FileEffectJournal(path, anchor, True)` 등 bool 위치 인자(`require_anchor`, `requires_release`, `delegated`, `one_execution`) | 키워드로 넘김 |
| `motif.agent.devtools.cli`, `python -m motif.agent.devtools` | `motif.agent.cli.commands`, `python -m motif.agent.cli`(`motif-agent` 명령은 그대로) |
| `bridge.contract.strict_json`, `MAXIMUM_DEPTH` | `core.digest.strict_json`, `MAX_JSON_DEPTH` |
| `ko.number.parse`·`ko.period.parse` 101–256자 입력이 `ValueError` | 읽음. 256자를 넘으면 `ValueError`. `extract`·`detect`·`hangul`·`text.normalize`는 1,000,000자를 넘으면 `ValueError` |
| 팩이 다른 문자 체계의 숫자를 읽음(`ko.number.parse("٣억")`) | `ValueError`. 전각 숫자는 읽음 |
| NO_PROXY의 `호스트:포트` 항목이 포트와 상관없이 맞음 | 맞지 않음(표준과 같음) |
| `ParsedNumber(...).to_dict()` 등 필드를 그대로 옮기던 `to_dict()` | `json_value(value)`(`motif.agent.core.values`, `motif.agent.blocks`에서도 가져옴). 같은 dict. 객체가 확실해야 하면 `json_object` |
| `motif.agent.blocks.values` | `motif.agent.core.values` |
| `fastapi.DEFAULT_STATUS_MAP`가 `dict`(고칠 수 있음) | 읽기 전용 `MappingProxyType`. 바꿔 쓰려면 `{**DEFAULT_STATUS_MAP, ...}`로 새 dict를 만들어 `status_map=`으로 넘김 |
| `calculate(ctx, expression, variables)` | `calculate(ctx, expression, variables=...)` |
| `tool.dispatch(ctx, tools, name, effect_id, arguments)` | `tool.dispatch(ctx, tools, name, effect_id=..., arguments=...)` |
| `ExecutionResult(run_id, COMPLETED, output, "error")` 등 상태와 맞지 않는 필드 | `ValueError` |
| `motif.agent.blocks.output.typed` | `motif.agent.sdk.schema` |
| Claude 도구 입력 스키마가 TypedDict, 타입 없는 인자는 아무 값 | JSON Schema dict. `Any`, `dict`, `list`, `int \| str` 같은 합 타입도 스키마가 있고, `Decimal` 인자는 문자열로 받습니다(도구 인자는 변환 없이 함수에 가므로). 타입 주석이 없는 인자와 가변 인자는 `TypeError`(전에는 `ValueError`) |
| `kr.identifier.validate`, `kr.phone.validate`가 길이와 상관없이 `Validation`을 돌려줌 | 256자를 넘으면 `ValueError` |
| 256단보다 깊이 중첩된 값으로 실행 요청·출력·스냅샷을 만들 수 있었음(저장 뒤 다시 읽지 못함) | `snapshot_of`가 만들 때 `UnverifiableValue`로 거부 |
| 감사 `emit(..., decision="...")`에 임의 문자열 | `AuditDecision` Enum 값 |
| 감사 대상 `model_call:<provider>.http`(외부 서비스) | `service_call:<provider>.http` |

호환되지 않는 변경은 "표준 블록과 Pack의 경계"에 모아 두었습니다. 나머지는 모두 추가입니다.

### 공개 이름 규칙과 확장 Pack 기반

- 공개 이름 문법: `motif.agent.sdk.naming`. 이름의 각 부분은 `[a-z][a-z0-9]*`(밑줄 없음)이고, 동작은 `VERBS`에 있는 동사입니다. `encode_name("ko.number.parse") == "ko_number_parse"`이며 `decode_name`으로 되돌릴 수 있습니다.
- 표준 블록을 `<주제>.<동사>` 경로로도 가져올 수 있습니다: `from motif.agent.blocks import pii; pii.mask(...)`. 새 경로는 `pii.mask`, `document.parse`, `date.resolve`, `tool.dispatch`, `entity.link`, `context.pack`, `template.render`, `state.track`, `ranking.merge`, `sql.query`, `sql.generate`, `output.generate`, `batch.classify`입니다. 기존 경로(`motif.agent.blocks.mask_pii` 등)는 그대로 쓸 수 있습니다.
- 블록의 `role`(감사 이벤트와 manifest에 기록되는 값)은 바뀌지 않습니다. `motif.agent.blocks.names`의 `PUBLIC_NAMES`/`ROLES`가 기존 role과 새 공개 이름을 잇고, `public_block("pii.mask")`가 블록을 돌려줍니다.
- `Pack(name, group=..., languages=..., locales=..., license=..., extends=...)`: 이름 규칙을 지키는 `Module`입니다. 도구 이름과 블록 role은 `<pack>.<주제>.<동사>`여야 하고, 표준 블록 이름(`pii`, `sql`, `classify` 등)은 Pack 이름으로 쓸 수 없습니다. 앱은 `app.include(pack)`로 명시한 Pack만 씁니다. 같은 정식 이름을 두 Pack이 등록하면 지금처럼 거부됩니다.
- `motif.packs` entry point로 설치된 Pack을 찾습니다: `find_packs()`는 아무것도 import하지 않고 목록만 돌려주며, `load_pack()`은 Pack이 entry point 이름과 같은지 확인합니다. CLI: `motif-agent pack list [--load] [--format json]`.
- 공통 계약 타입 `motif.agent.contracts`: `ParsedNumber`, `ParsedDate`, `ParsedPeriod`, `ParsedQuantity`, `Money`. 숫자는 `Decimal`이고 JSON에서는 문자열입니다. 언어별 Pack이 서로 의존하지 않고 같은 결과 계약을 쓰기 위한 것입니다.
- Claude Agent 브리지: 이름이 같은 도구 두 개를 넘기면 조용히 덮어쓰지 않고 거부합니다. `claude_tools(..., names="route")`와 `mcp_names(..., names="route")`는 함수 이름 대신 정식 이름(`mail.send` → `mail_send`)을 씁니다. 기본값은 이전처럼 함수 이름입니다.
- `scripts/check_naming.py`가 `make lint`에서 공개 import 경로, 표준 블록 이름, 설치된 Pack을 검사합니다.

### 첫 Pack: `ko` (한국어)

- `from motif.packs.ko import number, period, quantity, hangul`. 모두 결정론적이며 모델을 부르지 않습니다. `motif-agent`에 함께 설치되고 `motif.packs` entry point로 찾을 수 있습니다.
- `number.parse("삼억 오천만")`, `number.parse("3억 5천만")`, `number.parse("스물다섯")` → `ParsedNumber`. `약 3억`은 `exact=False`입니다.
- `number.extract(text)`는 문장 속 숫자를 위치와 함께 찾습니다. 아라비아 숫자가 들어간 수(`1,500만 이상`, `3억이`)는 항상 찾고, 한글로만 쓴 수(`이천 명`, `삼억 오천만 원`)는 뒤에 단위어(원, 명, 개 등)가 올 때만 찾습니다. `구조`, `이천에`, `만약` 같은 낱말을 숫자로 읽지 않기 위해서입니다.
- `period.parse("1년 2개월")` → `ParsedPeriod`(`P1Y2M`). `두 달`, `2주`, `열흘`, `보름`도 읽습니다. 주는 7일로 셉니다.
- `quantity.parse("2.5킬로")` → `ParsedQuantity`(단위는 UCUM 코드 `kg`). 무게, 길이, 넓이, 부피, 퍼센트를 읽습니다.
- `hangul.decompose("한글")` → `ㅎㅏㄴㄱㅡㄹ`, `hangul.decompose("한글", initials=True)` → `ㅎㄱ`, `hangul.compose`는 그 역입니다.
- 앱이 `app.include(pack)`을 하면 Agent가 같은 기능을 도구 `ko.number.parse`, `ko.number.extract`, `ko.period.parse`, `ko.quantity.parse`, `ko.hangul.decompose`, `ko.hangul.compose`로 씁니다.
- 한국어 날짜 규칙(`ko.date.resolve`)과 한국어 텍스트 정규화(`ko.text.STEPS`)는 표준 블록 `date.resolve`와 `normalize`에 인자로 넘깁니다(아래 "표준 블록과 Pack의 경계").
- 공개 API 스냅샷과 coverage가 `motif.packs`도 포함합니다.

### Pack: `kr` (대한민국)

- `identifier.validate(value, kind)`: 사업자등록번호(`business`)와 법인등록번호(`corporate`)는 검증 숫자까지, 주민·외국인등록번호(`resident`)는 생년월일과 성별 숫자를 확인합니다. 2020년 10월 이후 주민등록번호에는 검증 숫자가 없어서 검증 숫자는 보지 않습니다. 결과는 공통 계약 `Validation`(`valid`, 표준 형식의 `value`, `reason`)입니다. 형식만 확인하며 실제로 발급된 번호인지는 알 수 없습니다.
- `identifier.detect(text)`는 하이픈으로 쓴 주민·사업자·법인등록번호를 찾고 각각 검증합니다.
- `phone.normalize("+82 10 1234 5678") == "010-1234-5678"`, `phone.validate`. 휴대전화, 지역번호, 070, 080, 15xx·16xx·18xx 대표번호를 읽습니다.
- `patterns.PATTERNS`는 표준 `pii.mask` 패턴에 휴대전화·지역번호, 주민·사업자·법인등록번호, 여권번호, 운전면허번호를 더합니다: `pii.mask(ctx, text, patterns=patterns.PATTERNS)`.
- Agent 도구: `kr.identifier.validate`, `kr.identifier.detect`, `kr.phone.validate`, `kr.phone.normalize`.
- 영업일 계산은 넣지 않았습니다. 설·추석 같은 음력 공휴일과 임시공휴일은 공식 특일 정보가 필요해서, 그 자료를 가져오는 연동 Pack과 함께 만드는 편이 정확합니다.
- 공통 계약에 `Validation`을 추가했습니다.

### Pack: `zh` (중국어)

- `number.parse`: 간체·번체·갖은자(`三亿五千万`, `參億伍仟萬`, `叁亿伍仟万`), 아라비아 숫자와 단위(`3.5亿`, `1,500万`), 전각 숫자, `零` 자리 표시(`一千零五`, `一千零十`), 구어 생략(`三万五` = 35000, `一千五` = 1500), `万亿`을 읽습니다. `约`, `多`, `余`, `左右`는 어림수로 표시합니다. `兆`는 지역마다 뜻이 달라 읽지 않습니다.
- `number.extract`: 아라비아 숫자가 들어간 수는 항상 찾고, 한자로만 쓴 수는 뒤에 양사(个, 元, 人 등)가 올 때만 찾습니다. `一起`, `统一`, `万一`, `千万`을 숫자로 읽지 않기 위해서입니다.
- `period.parse("一年两个月")` → `P1Y2M`. `两周`, `10天`, `半年`, `一年半`도 읽습니다. `三月`처럼 `个` 없는 `月`은 달 이름이라 기간으로 읽지 않습니다.
- `quantity.parse("2.5公斤")` → `kg`, `百分之三十` → 30 `%`. `斤`, `两`은 지역마다 크기가 달라 읽지 않습니다.
- 간체·번체 변환과 병음은 넣지 않았습니다. 정확하려면 사전 자료가 필요해서, 일부만 담은 표로 만들지 않았습니다.

### Pack: `en` (영어)

- `number.parse`: `three hundred fifty million`, `350 million`, `3.5 billion`, `twenty-five`, `a hundred and five`, `3 million 500 thousand`. `about`, `around`, `or so`, `odd`는 어림수로 표시합니다.
- `number.extract`: 문장 속에서 수로 읽히는 가장 긴 낱말 묶음을 찾습니다. `the one`, `no one`처럼 대명사로 쓰인 `one`과 관사 `a`는 수로 읽지 않고, `COVID-19`의 19처럼 이름에 붙은 숫자도 찾지 않습니다.
- `period.parse("2 years and 3 months")` → `P2Y3M`. `three weeks`, `a fortnight`, `1 year, 2 months`도 읽습니다.
- `quantity.parse`: 미터법 단위(영국·미국 철자)와 파운드, 온스, 마일, 피트, 인치, 제곱피트(UCUM `[lb_av]` 등), 퍼센트. `ton`과 `gallon`은 미국과 영국에서 크기가 달라 읽지 않습니다.

### Profile: 블록 설정을 런타임에 한 번 지정

- `Profile(name, {setting: value})`: 블록과 검증기가 기본값 대신 쓸 설정의 이름 붙은 묶음입니다. `Runtime.development(profile=...)`, `Runtime.local(profile=...)`, `App(...)`·`App.secure(...)`·`App.development(...)`의 `profile=`로 지정합니다.
- 우선순위는 호출 인자 → 런타임의 Profile → 블록 기본값입니다. 블록 본문은 Profile을 모릅니다. `@block(..., settings=[...])`로 Profile이 채울 수 있는 keyword-only 인자를 선언하면, `@block` 래퍼가 호출자가 넘기지 않은 인자만 채웁니다. `Registrar.block`(앱·모듈·Pack)에도 같은 `settings=`가 있습니다.
- 설정 키(`Setting`)는 블록이 소유하고 `<주제>.<인자>`로 이름 붙입니다: `pii.patterns`, `date.rules`, `normalize.steps`. 값은 Profile을 만들 때 검사하므로, 잘못된 값은 블록이 처음 실행될 때가 아니라 Profile을 만들 때 거부됩니다.
- `Profile.merge(ko.profile, kr.profile)`는 이름이 `ko+kr`인 Profile을 만듭니다. 두 Profile이 같은 설정을 가지면 거부합니다.
- 감사 기록: Profile이 있으면 RUN_STARTED에 `profile` 속성이 붙고, Profile에서 인자를 채운 블록의 BLOCK_STARTED에도 `profile` 속성이 붙습니다.
- `PiiVerifier`는 `patterns`를 받지 않았으면 런타임의 Profile에서 `pii.patterns`를 가져옵니다. 그래서 마스킹과 검증이 같은 패턴을 씁니다. 검증기는 런타임을 만들 때 한 번 설정됩니다. 같은 검증기가 실행마다 다른 결과를 내지 않도록 실행 단위 Profile은 두지 않았습니다.
- Pack Profile: `ko.profile`(`date.rules`, `normalize.steps`), `kr.profile`(`pii.patterns`).
- `extract.library`: 여러 개체 유형의 패턴을 유형 이름별로 모은 묶음입니다. 호출에서 요청한 유형의 패턴만 가져다 쓰고, 나머지 유형은 무시합니다. `extract(..., library=...)`로 직접 넘기거나 Profile로 줄 수 있습니다.
- `guardrail.baseline`: 주어진 `checks` 뒤에 항상 실행되는 검사입니다. `guardrail(..., baseline=...)`로 직접 넘기거나 Profile로 줄 수 있습니다.
- 공개 API 스냅샷이 Pack의 group, 도구 ID, 블록 role, 검증기와 Profile의 설정 이름도 기록합니다. Pack에 새 기능이 생기면 리뷰에서 스냅샷 변경으로 드러납니다.

### 표준 블록과 Pack의 경계

- 원칙: 표준 블록(`motif.agent`)은 처리 방식, 공통 계약, 표준의 **형식**을 담고, Pack(`motif.packs`)은 한 언어·국가·도메인·포맷·프로토콜·서비스에만 맞는 낱말, 코드 목록, 할당표, 법·규정을 담습니다. 판정 기준과 연결 방식은 `CONTRIBUTING.md`에 있습니다.
- `scripts/check_boundary.py`가 `make lint`에서 다음을 검사합니다.
  - 표준 블록은 Pack을 import하지 않습니다.
  - Pack은 `motif.agent`의 공개 경로만 쓰고 다른 Pack을 import하지 않습니다.
  - 표준 블록의 문자열(독스트링·주석 제외)에는 한글·한자·가나와 국가 전화 코드(`+82` 등)가 없습니다. 예외 목록은 비어 있습니다.

**호환되지 않는 변경**: 표준 블록에 있던 한국어·한국 자료를 모두 Pack으로 옮겼습니다. 한국어를 다루던 코드는 아래처럼 Pack을 인자로 넘기세요.

| 이전 | 이후 |
|---|---|
| `resolve_date(ctx, "내일", today=...)` | `date.resolve(ctx, "내일", today=..., rules=ko.date.resolve)` |
| `resolve_date.resolve_by_rules(...)` | `motif.packs.ko.date.resolve(...)` |
| `mask_pii(ctx, text)`가 한국 휴대전화·지역번호·주민등록번호를 가림 | `pii.mask(ctx, text, patterns=kr.patterns.PATTERNS)` |
| `normalize(ctx, text)`가 호환 자모(`ㅋ`, `ㄱ`)를 그대로 둠 | `normalize(ctx, text, steps=ko.text.STEPS)` |

- `date.resolve`
  - `rules=` 인자로 날짜 규칙을 받습니다.
  - `rules`를 빼면 `2026-03-01` 같은 ISO 8601 날짜 하나만 규칙으로 읽고(`resolve_date.resolve_by_iso`), 나머지는 `model`이 있으면 모델에 묻습니다.
  - `resolve_by_rules`는 없어졌습니다.
  - 블록 설명은 "Resolve a date expression to a date"로 바꿨습니다. role은 그대로입니다.
- `pii.DEFAULT_PATTERNS`는 국가와 무관한 `email`과 `card_number`뿐입니다. `mobile_phone`, `resident_number`, `landline_phone`은 `kr.patterns.KOREAN_PATTERNS`로 옮겼습니다.
  - `kr.patterns.PATTERNS`는 `DEFAULT_PATTERNS`와 `KOREAN_PATTERNS`를 합친 것이며, 이전 기본값과 같은 번호를 가립니다.
  - 한국 데이터를 다루는 앱이 `patterns`를 넘기지 않으면 주민등록번호가 가려지지 않으니 꼭 확인하세요.
- 표준 유니코드 단계(`normalize.STEPS["unicode"]`)는 이제 NFKC 그대로입니다. 호환 자모를 지키는 정규화는 `ko.text.normalize`이고, `ko.text.STEPS`는 이를 넣은 표준 단계 묶음입니다.
- `ko` Pack에 `date`와 `text` 모듈이 추가됐습니다.

### Pack: en·zh 날짜 규칙

- `en.date.resolve`, `zh.date.resolve`: 표준 블록 `date.resolve`에 넘기는 날짜 규칙입니다. 표현 전체가 날짜 하나일 때만 읽습니다.
  - 영어: `tomorrow`, `in two weeks`, `3 days ago`, `Friday next week`, `March 5th, 2027`, `end of next month`
  - 중국어: `明天`, `三天后`, `下周五`, `2027年3月5号`, `下个月底`
- 범위, 기한, 그리고 뜻이 갈리는 표현(`next Friday`, `3/5`, `星期五`)은 `None`을 돌려줘 모델에 넘깁니다.
- `en.profile`, `zh.profile`이 `date.rules`를 설정합니다.

### Pack 확장

- `Pack(name, ..., extends=base)`: 같은 이름의 다른 Pack을 바탕으로 도구·블록·검증기·에이전트를 이어받고 자기 것을 더합니다. 이름과 group은 바탕 Pack과 같아야 하고, 바탕 Pack의 도구를 다시 등록하면 거부됩니다. 앱은 둘 중 하나만 `include`합니다.
- `Pack`의 `distribution` 인자를 없앴습니다. `motif-agent pack list`는 entry point가 속한 설치 배포 이름을 계속 보여 줍니다.

### 문서 파싱: Provider가 읽는 형식

- `ParserProvider.media_types`: Provider가 읽는 미디어 타입입니다. 기본값은 이전과 같은 PDF·PNG·JPEG이고, 포맷 Pack의 Provider는 자기 형식을 선언합니다. `document.parse`는 모델에는 이전 목록을, Parser Provider에는 그 Provider의 목록을 적용합니다.

### 외부 호출: `ctx.http(provider)`

- `app.provider(name, origins=[...])`로 등록한 provider의 HTTP 클라이언트를 블록 안에서 얻습니다. 앱 객체 없이 `ctx`만 있으면 됩니다.
- 모든 요청은 권한 검사를 받고, 허용된 origin으로만 나가며, `model_call:<provider>.http`로 감사됩니다. 클라이언트는 실행이 끝나면 닫힙니다.
- 연동 Pack은 이 API로 외부 서비스를 부릅니다. provider의 transport가 붙이는 인증 정보는 중재가 끝난 뒤에 더해지므로 감사 기록에 남지 않습니다.

### 주석과 docstring 정리

- 코드 주석을 지웠습니다. 도구 지시 주석(`type: ignore`, `noqa`, `pragma`)은 남겼습니다.
- docstring은 시그니처로 알 수 없는 계약(반올림, `None`의 뜻, 우선순위, 보안 동작)만 한 줄로 남겼습니다. 비공개 함수와 시그니처를 되풀이하는 docstring은 지웠습니다. 모델에 도구 설명으로 전달되는 `_tools.py`의 docstring은 그대로 둡니다.
- 지워진 사용 예는 `docs/packs.md`와 `docs/packs.ko.md`로 옮겼습니다.

### 배포 분리: 릴리스는 한 번에, 설치는 골라서

- 한 태그로 `motif-agent`(코어)와 `motif-pack-{ko,kr,zh,en,finance,hwpx,dart}` 8개 배포본을 같은 버전으로 함께 릴리스합니다.
- `pip install motif-agent`는 코어만 설치합니다. 팩은 `pip install "motif-agent[ko,finance]"`처럼 extra로 고르고, `[all]`은 일곱 팩을 모두 설치합니다.
- 팩은 `packs/<그룹>/<팩>/`에서 각자의 pyproject, README, 테스트를 가진 배포본이 되었습니다. import 경로(`motif.packs.<팩>`)는 그대로입니다.
- finance 팩에 영역이 생겼습니다: `motif.packs.finance.loan`(interest, repayment, schedule, verifiers)과 `motif.packs.finance.valuation`(npv, irr). 도구 ID(`finance.<주제>.<동사>`)는 바뀌지 않습니다.
- `motif.agent.sdk.testing`에 `running()`과 `verified()`를 공개 테스트 도우미로 추가했습니다.
- 코어 테스트는 팩을 import하지 않고, 팩 테스트는 다른 팩을 import하지 않습니다. `scripts/check_boundary.py`가 이를 검사합니다.
- `scripts/set_version.py`로 코어와 모든 팩의 버전과 정확한 고정(`==`)을 한 번에 바꾸고 일치를 검사합니다.
- `scripts/check_dist.py`가 8개 배포본의 내용, 진입점, 라이선스, 테스트 포함 여부를 검사하고, `--install`로 코어만 설치, `[ko]`, `[all]` 설치를 새 가상환경에서 확인합니다.
- `scripts/test_pack.py`로 각 팩을 코어와 그 팩만 설치한 환경에서 커버리지 100%로 시험하고, CI가 팩마다 이를 실행합니다.
- `scripts/new_pack.py <이름> --group <그룹>`으로 새 팩의 뼈대를 만들고 코어의 extra, 작업 공간, 개발 의존성에 등록합니다.
- README와 `docs/packs.md`·`docs/packs.ko.md`에 팩별 설치 방법을, CONTRIBUTING에 성장 기준, 리뷰 다섯 원칙, 새 팩 체크리스트를 적었습니다. 계약을 코어로 올리는 기준은 "두 팩 이상이 같은 모양의 결과를 주고받을 때"로 바꿨습니다.

### 공통 처리 방식을 코어로

- `motif.agent.bridge.transport.CredentialTransport`: 인자나 환경 변수에서 API 키를 읽어, 중재를 거친 뒤 upstream 요청에만 쿼리 파라미터나 헤더(`prefix=` 지원)로 붙입니다. 응답 본문 크기를 제한하고, upstream 오류와 `repr`에서 키를 `<hidden>`으로 가립니다. 크기 초과는 `ResponseTooLarge`, 그 밖의 upstream 오류는 `UpstreamError`입니다. 연동 팩은 보안 로직을 다시 짜지 않고 이 장치를 설정해 씁니다.
- `dart.KeyTransport`는 `CredentialTransport` 설정으로 바뀌었습니다. 동작(`DART_API_KEY`, `crtfc_key`, 10 MiB 제한, `ResponseError`)은 그대로입니다.
- `motif.agent.contracts.number`: 숫자 읽기 공통 함수 `convert`(자릿수 상한이 있는 아라비아 숫자 읽기), `normalize`(읽은 값 정규화), `search`(위치 앞 제한된 구간에서만 패턴 찾기)와 상수 `MAX_DIGITS`, `PRECISION`, `WINDOW`를 추가했습니다. ko·zh·en 팩이 이 함수를 쓰고, 낱말 목록과 경계 규칙은 팩에 남습니다. 결과는 바뀌지 않습니다(무작위 입력 약 45만 건 비교).

### 표준 블록 경로 일원화

호환용 별칭은 두지 않습니다.

- 표준 블록마다 경로가 하나입니다. 옛 패키지 `mask_pii`, `resolve_date`, `parse_document`, `dispatch_tool`, `link_entity`, `pack_context`, `render_template`, `track_state`, `merge_ranked`, `query_sql`, `text_to_sql`, `structured_output`를 없애고 구현을 `pii`, `date`, `document`, `tool`, `entity`, `context`, `template`, `state`, `ranking`, `sql`, `output` 패키지로 옮겼습니다. `classify_batch`는 `batch.classify`입니다.
- 블록 함수 이름은 동사입니다(`pii.mask`는 `mask`). `@block` role은 공개 이름(`pii.mask`, `date.resolve`, `sql.generate` 등)이라 감사 기록, 매니페스트, trace의 role 값이 바뀝니다.
- `pymupdf_provider()`·`docling_provider()`는 `document.ParserProvider.pymupdf()`·`ParserProvider.docling()`입니다. `resolve_by_iso`, `placeholders`, `next_state`, `violations`는 공개 이름에서 빠졌습니다.
- 파서 provider의 action과 문서 모델 요청의 `task`가 `"parse_document"`에서 `"parse"`로 바뀌었습니다.
- `motif.agent.blocks.names`를 없앴습니다. 표준 블록 이름은 `motif.agent.blocks.catalog.standard_names()`로 얻습니다.
- 블록별 `settings` 모듈을 각 블록의 `service` 모듈로 합쳤습니다. 설정은 패키지에서 같은 이름(`pii.patterns`, `date.rules` 등)으로 가져옵니다.
- `rerank.cross_encoder_provider(name, encoder)`는 `RerankProvider.cross_encoder(name, encoder)`입니다.
- guardrail 검사 함수 `length_check`·`pattern_check`·`model_check`는 호출 가능한 frozen dataclass `LengthCheck`·`PatternCheck`·`ModelCheck`입니다. 인자와 검사 동작은 같고, 잘못된 인자는 생성할 때 거부합니다.
- `normalize.normalize_unicode`·`remove_control_characters`·`collapse_whitespace`는 공개 이름에서 빠졌습니다. 같은 단계는 읽기 전용 `normalize.STEPS["unicode"]`·`STEPS["control"]`·`STEPS["whitespace"]`로 가져오고, `DEFAULT_STEPS`는 이 세 단계를 차례로 담습니다.
- `scripts/check_naming.py`는 한 단어 블록을 포함한 모든 표준 블록 패키지와 `motif.agent.contracts`의 모든 모듈에서 내보낸 함수 이름이 승인된 동사인지 검사합니다. 명사 블록 `guardrail`만 예외입니다.

### 마지막 점검 결함 수정

- `CredentialTransport`: upstream 응답 헤더(`Location` 등)에 키가 되돌아오면 `<hidden>`으로 가립니다. 리다이렉트를 따라갈 때 키가 에이전트 코드나 중재 기록으로 들어가지 않습니다. 공백이 `+`로 인코딩된 키도 가립니다.
- `contracts.number.convert`: `1,5`, `12,34,5`처럼 세 자리씩 묶이지 않은 쉼표는 천 단위 구분자로 읽지 않고 거부합니다.
- `contracts.number.normalize`: `PRECISION` 자리 이상의 큰 정수 값에서 `InvalidOperation`이 나던 문제를 고쳤습니다. 이런 값은 가장 짧은 형태로 돌려줍니다.
- `Pack(extends=base)`: 언어·로케일 코드가 잘못되어 만들기가 실패해도 기반 팩이 닫히지 않습니다.
- `Profile`: 프로필이 가진 `Setting`이 살아 있는 동안 같은 이름의 `Setting`을 다시 정의할 수 없습니다. `+`는 `Profile.merge`가 만든 이름에만 쓰입니다.
- en: 통화 기호 뒤에 붙은 `k`·`m`·`mn`·`bn`·`tn`을 배수로 읽습니다(`$3.5bn` → 3500000000). 통화 기호가 없으면 값은 그대로 두고 근사(`exact=False`)로 표시합니다. 단독 `m`은 미터와 구분할 수 없어 그대로 둡니다. "and a half"를 읽습니다(`a million and a half` → 1500000). 통화 기호 앞의 부호를 적용합니다(`-$5` → -5).
- zh: `第3条`처럼 `第` 바로 뒤의 숫자는 서수이므로 `extract`가 건너뜁니다.
- ko: `date.resolve`가 `today`로 `datetime`을 받으면 en·zh처럼 거부합니다.
- en·ko: `in about three weeks`, `약 3주 후`처럼 어림한 개수로 표현한 날짜는 정확한 날짜로 바꾸지 않고 `None`을 돌려줍니다.

### 전체 점검 결함 수정

**보안**
- `ctx.http(...)`·`MediatedHttp.client`: 중재를 우회할 수 있는 옵션(`transport`, `mounts`, `proxy`, `event_hooks`, `trust_env` 등)을 거부하고 허용 목록(headers, timeout, params, base_url, cookies, auth, follow_redirects, max_redirects)만 받습니다. 환경 프록시는 항상 무시합니다.
- `guardrail`: 호출자가 `baseline=()`을 넘겨도 Profile의 `guardrail.baseline`이 빠지지 않습니다(`Setting(append=True)`).
- `OutputGate(profile=)`: 출력 검증기도 Profile 설정을 씁니다.
- `hwpx`: XML 파서 자체에서 DOCTYPE·ENTITY를 거부하고 NUL 바이트(BOM 없는 UTF-16)를 막습니다. 요소 수, 표 개수, 문서 전체 표 셀 수에 상한을 두고, 같은 구역 파일은 한 번만 읽습니다.
- `dart`: 응답 본문을 10 MiB로 제한하고, upstream 예외에서 키가 든 요청을 지운 뒤 다시 발생시킵니다.

**코어**
- 기본값이 `None`인 인자에 `None`을 명시해도 Profile 값을 씁니다. 같은 이름의 `Setting`을 두 번 만들면 거부합니다. `Runtime`은 `profile` 타입을 먼저 검사합니다. `sdk.profile.configured`는 공개 API에서 뺐습니다.
- `Pack`·`App`은 같은 블록 role의 중복 등록을 거부하고, `Pack(extends=base)` 뒤에는 `base`에 더 등록할 수 없습니다.
- 닫힌 실행에서는 `ctx.http` 클라이언트를 만들 수 없습니다. `Runtime.development(providers=[MediatedHttp(...)])`로 만든 런타임에서도 `ctx.http`를 씁니다.
- `document.parse`는 `ModelProvider`·`ParserProvider`만 받고 `media_types`를 검사합니다.
- 기본 카드 번호 패턴에서 발급사 번호 범위를 뺐습니다. 구분자 없는 연속 숫자는 15~16자리만 카드 번호로 봅니다(13자리 바코드·주민등록번호·타임스탬프 오인 방지).
- 공개 묶음 정리: `pii.find_pii` → `pii.detect`. `date.resolve_by_iso`, `sql.violations`, `state.next_state`, `template.placeholders`, `document.docling_provider`, `document.pymupdf_provider`는 공개 묶음에서 빠졌습니다.

**검사 스크립트**
- `check_naming`: Pack의 도구 ID·블록 role·Profile 설정 이름과, 팩·표준 블록 묶음이 내보내는 함수 이름(동사 하나)을 검사합니다. 공개 이름에 쓸 수 없는 단어를 원문 대신 해시로 검사합니다.
- `check_boundary`: Pack은 코어 모듈의 `__all__`에 있는 이름만 import합니다. `importlib`로 Pack을 불러오는 것도 찾고, 반각 가나·한글, 한글 자모 확장, CJK 호환·확장 한자, 전각 국가번호도 찾습니다.
- `check_style`: 도구 지시 주석 뒤의 설명을 막고, 현재 시각 읽기를 AST로 별칭까지 찾습니다. 계산된 에러 경로는 알려진 이름만 받고, 팩의 대문자 상수는 읽기 전용이어야 합니다.

**ko**
- `date.resolve`: 주를 밝히지 않은 요일은 KeyError 대신 `None`입니다. "다다음 주"·"저번 주"·"담주", "1년 후", "한 달 후", "일주일 후", "이틀 후", "2026. 12. 25."를 읽습니다.
- `number.extract`: 단위 뒤에 다른 말이 와도 끝까지 읽습니다("2조 4천억원으로" → 2.4조). "제3조"·"구조대"는 숫자로 보지 않습니다. 부호("-", "마이너스"), 고유어 수("다섯 개", "스무 살"), "백여 명", "100만 원 정도"를 읽습니다.
- `number.parse`: "300여", "100만 정도", "서른 셋", "영점오"를 읽고, 40자리를 넘는 수와 100자를 넘는 입력은 `ValueError`입니다. `extract`는 선형 시간입니다.
- `period.parse`: "반년", "1년 반", "6개월 반", "3년간", "2개월 동안"을 읽고, 0이거나 어림인 기간은 거부합니다. `quantity.parse`: 제곱킬로미터, 호환 단위 기호(㎏ ㎞ ㎝ ㎜ ㎖ ℓ), 대문자 단위를 읽습니다. `hangul.compose`가 겹받침·겹모음을 합칩니다.

**zh·en**
- 28자리가 넘는 수의 `InvalidOperation`을 고쳤습니다(40자리 초과는 `ValueError`). `extract`가 부호를 유지하고, 숫자 바로 뒤 하이픈은 범위로 봅니다. 긴 입력에서 선형 시간입니다.
- en: 단위가 붙은 수(`2.5kg`), `1,2,3`, `about $5 million`, `approx. 300`, `Sept`, `in a fortnight`, `end of month`, `a year and a half`, `5 KG`, `100 sq. ft.`를 읽고, 절 번호·`twenty-first`·`two-thirds`·`no-one`은 숫자로 보지 않습니다. `this Friday`가 지난 날이면 `None`입니다.
- zh: `一千多万`, `三十多岁`, `三点一四`, `二〇二四年`, `十二月二十五日`, `2026/12/25`, `两个礼拜`, `一个半月`, `一年零三个月`, `5㎏`, `10公分`을 읽고, `近300`·`约合人民币700亿元`을 어림수로 봅니다.

**finance·kr·dart**
- finance: 이자를 `잔액 × 연이율 / 12`로 계산한 뒤 한 번만 반올림해, 상환표가 자기 검증기에서 실패하던 문제를 고쳤습니다. IRR은 0.2% 간격으로 훑어 가장 낮은 근을 찾습니다(현금흐름 1000개까지). 입력 크기에 상한을 두고 decimal 신호를 `ValueError`로 바꾸며, 아주 작은 이율도 정확히 계산합니다. `InterestVerifier`(버전 2)는 `places` 기본 2자리, `basis` 등 형식을 검사합니다.
- kr: 880으로 시작하는 13자리 바코드를 주민등록번호로 보지 않습니다. 지역번호를 실제 번호 체계에서 만들고, 080·060·050x 안심번호·15xx/16xx/18xx와 구분자 앞뒤 공백을 인식합니다. 주민·법인 양쪽으로 유효한 번호는 둘 다 보고합니다.
- dart: 숫자는 ASCII만 받고, 빈 목록에서도 페이지 정보를 유지합니다. 너무 깊은 JSON은 `ResponseError("invalid")`입니다.
- 모든 팩의 모듈 상수는 읽기 전용(`MappingProxyType`, tuple, frozenset)입니다.

### Pack 점검 수정

- `ko.number.extract`, `zh.number.extract`, `en.number.extract`: 낱말 안에 든 어림 표시어를 어림수로 읽지 않습니다. 예: 계약 3건, 예약 5건, 预约三个, 合约5个, roundabout 5. 중국어는 띄어쓰기가 없어 '约'로 끝나는 합성어(预约, 合约, 条约 등)를 따로 제외합니다.
- `en.number.parse`: `about`, `minus` 같은 낱말 접두어 뒤에는 공백이 있어야 합니다(`aboutfive`는 거부).
- `ko.period.parse`: 숫자 '일'이 들어간 한자어 수를 읽습니다(`십일개월`, `이십일 년`, `삼십일일`). 입력은 100자로 제한합니다.
- `zh.number.parse`: 같은 큰 단위의 반복(`五万三万`)과 순서가 맞지 않는 단위(`五万三亿`)를 거부합니다. `万亿` 곱셈은 첫 큰 단위 바로 뒤에서만 허용합니다(`一万亿五千万`은 그대로 읽음).
- `finance`: 반올림할 수 없을 만큼 큰 금액은 `decimal.InvalidOperation` 대신 `ValueError`를 냅니다. `RepaymentVerifier`는 예외로 멈추지 않고 `field_invalid`로 FAIL을 냅니다.
- `finance.interest.calculate`, `dart.filing`: `datetime`을 받으면 날짜만 씁니다. 이전에는 `date`와 섞으면 `TypeError`가 났습니다.
- `hwpx.table.extract`: 최상위 표만 돌려줍니다. 안쪽 표는 바깥 셀의 내용으로 한 번만 나옵니다.
- `ko.date.resolve`의 닿지 않는 분기를 정리했고, Pack 커버리지를 다시 100%로 맞췄습니다.

### 코드 스타일 검사

- ruff 규칙 추가: `BLE`(넓은 except), `T20`(print), `TID`(상대 import 금지). 기존의 의도된 넓은 except 53곳에는 `noqa: BLE001`을 붙였습니다.
- `scripts/check_style.py`를 `make lint`에 추가했습니다. 주석, 여러 줄 docstring, 에러 메시지의 경로(코어와 팩 전체), 팩의 `float()`, clock 밖의 현재 시각 읽기, 테스트 파일 이름을 검사합니다.
- 경로 없이 나가던 내부 오류 메시지 42곳(기록 해석, replay, 정책 번들, 설정 검사 등)에 자기 파일 경로를 붙였습니다. 다른 오류를 감싸는 메시지에는 안쪽 경로가 이어서 나옵니다(예: `...: not valid JSON: bridge/contract.py: duplicate key 'version'`).
- 테스트 파일 33개의 이름을 `test_<영역>_<주제>.py`로 바꿨습니다.
- 에러 메시지의 경로 두 곳(`sdk/agents/agent_calls.py`, `app/checks.py`)을 고치고, `ext/storage/postgres.py`의 `TypeVar`를 PEP 695 문법으로 바꿨습니다.
- CONTRIBUTING에 "코드 스타일" 절을 추가해, CI가 검사하는 규칙과 리뷰로 지키는 규칙을 나눴습니다.

### Pack 층과 구현 규칙 검사

- Pack은 층을 가집니다: `language` → `locale` → `format`·`protocol` → `integration` → `domain` → `governance`. Pack은 아래층 Pack만, 자기 `pyproject.toml`의 의존성에 `motif-pack-<이름>`으로 적었을 때 import할 수 있습니다. `scripts/check_boundary.py`가 검사하고, `locale` Pack이 금액(`Money`)을 다루는지도 검사합니다.
- 팩 소스에 ruff 규칙을 더했습니다: 순환 복잡도 10(`C90`), 인자 6개와 위치 인자 4개(`PLR0913`, `PLR0917`), 분기 수(`PLR0912`), bool 위치 인자 금지(`FBT001`, `FBT002`), ASCII 이름(`PLC2401`, `PLC2403`), 쓰이지 않는 `noqa`(`RUF100`). `noqa`에는 `# noqa: CODE -- 사유`로 사유를 붙일 수 있습니다.
- `scripts/check_shape.py`(`make lint`): 기본값 있는 인자는 키워드 전용, 세 개 이상의 튜플 대신 dataclass, 함수 본문의 숫자는 이름 붙은 상수, 문자열 상태 대신 enum, 루프 안의 상태는 객체 하나, 긴 분기 사슬 대신 경우별 함수 표, 사유 없는 `noqa` 금지(`MOT101`–`MOT108`).
- `scripts/check_naming.py`: 팩 식별자는 세 단어 이하이고 약어를 쓰지 않습니다. `locale`, `domain`, `governance` Pack은 `glossary.py`(원어 용어와 식별자, 피하는 낱말)를 두고, 식별자는 그 낱말을 쓰지 않습니다. `language` Pack은 ISO 639-1 코드, `locale` Pack은 ISO 3166-1 코드로 짓고, `locale` Pack의 도구는 식별·표기 동사만 씁니다.
- `scripts/check_wording.py`(`make lint`와 PR CI): 추적 파일, PR의 커밋 메시지와 제목·설명이 코드가 하는 일만 설명하는지 해시로 검사합니다.
- `scripts/new_pack.py`가 `language`·`locale` Pack에 코드를 적고, `locale`·`domain`·`governance` Pack에 `glossary.py`와 그 테스트를 만듭니다.
- 규칙에 맞춰 팩 코드를 정리했습니다: `en`·`zh`의 수 읽기는 상태 객체와 낱말별 처리 함수로 나눠 비공개 모듈(`en/_walk.py`, `zh/_hanzi.py`)로 옮겼고, `ko`의 날짜 읽기는 읽기 함수 표를 씁니다. 상환표 검증, IRR 구간, 한국어 단위어는 튜플 대신 dataclass를 씁니다. 관례 숫자(한 해의 달 수, 30/360 일수, 검증번호 자리, 전화번호 자리)는 이름 붙은 상수입니다.
- `kr`, `finance`에 `glossary.py`를 더했습니다.
- `scripts/check_boundary.py`가 `motif.agent` 안의 층도 검사합니다: `core` → `contracts`·`sdk` → `blocks`·`bridge`·`ext` → `devtools`·`recipes` → `app` → `cli`. 각 부분은 아래층만 import하고, 예외(`ALLOWED_UPWARD`)는 사유와 함께 두며 쓰이지 않는 예외는 실패로 보고합니다.
- `docs/packs.md`와 `docs/packs.ko.md`의 예제를 테스트가 실행합니다. 모든 이름이 있는지, 주석에 적은 값이 실제 결과와 같은지, 두 문서의 코드가 같은지 확인합니다.
- CI의 postgres 작업이 Postgres 저널 계약 테스트도 실행합니다.
- `scripts/check_naming.py`가 타입을 적은 용어표(`AVOID: MappingProxyType[...] = ...`, `new_pack.py`가 만드는 형식)도 읽습니다. 전에는 이 형식의 `AVOID`를 빈 표로 읽어 검사를 건너뛰었습니다.
- CONTRIBUTING을 코어와 Pack 전체의 규칙으로 다시 정리했습니다. 코드가 따르는 관례(모듈 배치, 오류 종류, 동사별 응답, 선택 의존성, 상한 이름)를 더했고, 규칙과 어긋나는 현재 코드를 "알려진 예외"에 모았습니다.
- CONTRIBUTING 14절에 자동 검사 전체 목록을 적었습니다: Makefile과 CI·배포 작업, ruff·mypy·pytest 설정, 검사 스크립트마다의 조건과 범위와 예외 목록, 저장소 규칙 테스트, 팩 격리 테스트, 배포본 검사.
- `core/digest.exact_json`(도구와 어댑터 결과를 읽는 곳)가 NaN·Infinity, 중복 키, 지나친 중첩을 `UnverifiableValue`로 거부합니다. 전에는 NaN을 그대로 받고, 중복 키는 마지막 값을 쓰고, 깊은 중첩에서 `RecursionError`가 그대로 나갔습니다.
- 모델 응답에서 JSON 객체를 찾는 함수를 `core/digest.json_object_in` 하나로 합쳤습니다. OpenAI 어댑터(`openai_completion`)도 이제 설명 문장 속 객체, 대문자 `JSON` 코드 펜스, 목록에 싸인 객체를 읽습니다. 전에는 이런 응답을 `{"text": ...}`로 돌려줬습니다.
- LangChain으로 감싼 도구(`LangChainTool.mediated`)의 결과를 SDK 도구와 같이 `exact_json`로 읽습니다.
- 저장 파일과 CLI 입력을 읽는 곳(persistence, sqlite 감사, 녹화, span 추적, 사람 검토, CLI)이 지나치게 중첩된 JSON을 손상된 자료나 사용법 오류로 보고합니다. 전에는 `RecursionError`가 그대로 나갔습니다.
- `model_proxy`는 사용자 이름이나 비밀번호가 든 `upstream` 주소를 거부합니다.
- 브리지가 스스로 만든 응답 봉투를 읽을 때 base64를 엄격하게 검사합니다(`validate=True`).
- ko·zh·en 팩의 낱말 목록 정규식에 `re.escape`를 씁니다(현재 낱말에는 특수 문자가 없어 결과는 같습니다).
- CI가 `uv lock --check`로 `uv.lock`이 `pyproject.toml`과 맞는지 확인합니다. 배포 작업은 `pyproject.toml`이 있는 팩만 셉니다. 필요 없던 fastapi mypy 예외와 `type: ignore` 두 개를 지웠습니다.
- 어디서도 쓰지 않던 내부 코드를 지웠습니다: `InMemoryReplayGuard`, `DelegationRule`, `TenantBoundary`, `BatchEffectJournal`, `validate_security_config`, `profile_requirements`, `LEGACY_FORMAT`, `RELEASE_EVENT_ATTRIBUTES`, `sdk.execution.runtime`의 재수출.

**호환되지 않는 변경**: 선택 인자를 키워드 전용으로 바꿨습니다.

| 이전 | 이후 |
|---|---|
| `dart.filing.fetch(ctx, corp, start, end, "A")`, `filing.encode(corp, start, end, "A")` | `kind="A"` |
| `dart.statement.fetch(ctx, corp, year, report, "CFS")`, `statement.parse(payload, "CFS")` | `division="CFS"` |
| `finance` 도구 함수의 `convention`, `method`, `places` | 키워드로 넘김 |
| `ko` 도구 `decompose_hangul(text, True)` | `initials=True` |

### Pack: `finance`

- 이자, 대출 상환, NPV, IRR을 `Decimal`로 결정적으로 계산합니다. 모델이나 네트워크를 부르지 않습니다.
- `interest.calculate`: 기간 단리 이자. 일수 계산 방식은 `act365`, `act360`, `thirty360`(30/360 US)입니다.
- `repayment.calculate`, `schedule.generate`: 원리금균등(`annuity`)·원금균등(`principal`)·만기일시(`bullet`) 상환 요약과 월별 상환표입니다. `places` 자리에서 ROUND_HALF_UP으로 반올림하고, 마지막 회차에서 잔액을 정확히 0으로 맞춥니다.
- `npv.calculate`, `irr.calculate`: 순현재가치와 내부수익률입니다. IRR은 구간을 탐색한 뒤 이분법으로 구하고, 근이 없으면 `ValueError`를 냅니다.
- `RepaymentVerifier`, `InterestVerifier`: 공개된 상환표와 이자 금액을 다시 계산해 검증합니다(`schedule_mismatch`, `interest_mismatch` 등).

### Pack: `hwpx`

- HWPX(한컴오피스 OWPML) 포맷 Pack입니다. 표준 라이브러리만 씁니다.
- `HwpxParser`: `document.parse`의 Provider입니다. 구역 하나를 한 페이지로 읽습니다.
- `text.extract`: 문단마다 한 줄로, 구역은 매니페스트 순서로 읽습니다. `table.extract`: 병합 셀의 내용은 왼쪽 위 칸에 두고, 병합된 나머지 칸은 빈 문자열입니다.
- ZIP 폭탄(크기·항목 수 제한)과 XML 엔티티 확장(DOCTYPE·ENTITY 거부)을 막습니다. 본문의 문단과 표만 읽고, 머리말, 각주, 글상자, 그림은 읽지 않습니다.

### Pack: `dart`

- 금융감독원 OpenDART 전자공시 API 연동 Pack입니다.
- `dart.filing.fetch`: 고유번호, 기간, 공시 유형으로 공시 목록을 조회합니다.
- `dart.statement.fetch`: 사업연도, 보고서 코드(11011~11014), 연결·별도(CFS·OFS)로 주요 계정을 조회합니다. 금액은 `Decimal`이고 `-`는 `None`입니다.
- 두 조회는 `ctx`가 필요해서 블록으로 만들었습니다. 요청은 `ctx.http("dart")`로 앱에 등록한 `dart` provider를 거쳐 권한 검사와 감사를 받습니다.
- API 키(`DART_API_KEY`)는 중재가 끝난 뒤 `KeyTransport`가 붙이므로 감사 기록에 남지 않습니다.
- 상태 코드 000은 정상, 013은 빈 결과로 읽고, 그 밖의 코드는 `ResponseError`로 처리합니다.

## 0.2.0 - 2026-12-03

기존 동작을 바꾸는 변경이 있어 마이너 버전을 올렸습니다. 공개 이름과 시그니처는 `tests/project/public_surface.json`이 고정하며, 이 브랜치에서 삭제되거나 바뀐 공개 이름은 없습니다.

### 효과 실행 안전성 (도입 감사 후속)

- 복구가 효과의 현재 상태가 아니라 이력을 보고 닫습니다. 이전 시도가 디스패치된 적이 있는 기록은 더 이상 `abandoned`(실행 안 됨)로 닫히지 않고 `unknown`을 유지하므로, 새 세대 id로 다시 실행되거나 원격 멱등 키가 바뀌지 않습니다.
- `unknown`인 효과를 재시도하다 디스패치 시점에 거부되면 `failed`가 아니라 `unknown`으로 남습니다.
- 디스패치 전에 저널 쓰기가 실패한 호출은 실행되지 않은 것으로 판정되어 같은 키로 다시 시작할 수 있습니다(새 세대 `id#N`은 디스패치된 적이 없는 기록에만 만들어지며, 그 규칙은 `core/effects.py` 한 곳에 있습니다). Postgres 저널에서는 살아 있는 lease를 가로채지 않습니다.
- 같은 효과 id의 동시 실행이 서로의 in-flight 표시를 지우던 결함을 고쳤습니다(복구가 실행 중인 효과를 `unknown`으로 닫을 수 있었음).
- 세대 체인에 속한 기록은 `InMemoryJournal(max_settled)`가 지우지 않습니다. 세대는 원래 기록과 경로·payload가 같을 때만 이어지며, 호출자가 넘기는 `effect_id`에는 세대 구분자 `#`을 쓸 수 없습니다(깨지는 변경).
- `JournaledBackend`: 확정된 효과 뒤 run 저장이 실패하거나, 결과가 불확실한 효과에서 저널이 실패하면 run이 `failed`가 아니라 `review_required`가 됩니다.
- 모든 저널 구현에 같은 계약 테스트(`tests/journal_contract.py`)를 적용합니다. Postgres는 `MOTIF_TEST_POSTGRES_DSN`이 있을 때 실행됩니다.
- 저장 형식과 `LEGAL_TRANSITIONS`는 바뀌지 않았습니다. 이전 버전으로 되돌려도 저널을 읽을 수 있습니다.

### 실패 결과 계약

- 효과에 관한 예외(`ToolOutcomeUnconfirmed`, `EffectIdConflict`, 효과 뒤의 `AuditWriteFailed`)는 `EffectError`이고, `JournalUnavailable`과 함께 `effect_id`, `state`, `certainty`(`EffectCertainty`), `retry_safe`를 가집니다. `effect_fields(error)`가 이를 JSON 필드로 돌려줍니다.
- 도구가 던진 원래 예외는 `__cause__`로 보존됩니다. 공개 메시지와 HTTP 본문에는 그 내용이 들어가지 않습니다. 실행되지 않았음을 아는 도구는 `DefinitelyNotExecuted`를 던집니다(이제 `motif.agent.sdk`에서 가져옵니다).
- 새 API: `ctx.retry(resource, action, value, effect_id=...)`, `await runtime.resolve_effect(effect_id, "confirmed" | "failed" | "human_review", operator=...)`. 둘 다 기존 실행 경로와 감사를 거치며, `resolve_effect`는 `unknown`인 효과만 받습니다.
- 요청 단위 재시도 판단: 같은 run에서 다른 효과에 이미 도달했다면 그 요청은 재시도 안전하지 않습니다(`ctx.effects_reached`, `retry_safe_of_error(error, context=ctx)`). FastAPI 본문의 `retry_safe`는 이 요청 단위 값입니다.
- `ctx.retry`와 `resolve_effect`가 보고하는 `certainty`는 저널 이력으로 계산합니다.
- FastAPI: 실행됐을 수 있는 효과 뒤의 감사 실패는 `503`이 아니라 `502 effect_unaudited`(Retry-After 없음)입니다. 실행되지 않았음이 확인된 저널 장애만 `503`+Retry-After입니다. `409`/`502`/`503` 본문에 `effect_id`, `state`, `certainty`, `retry_safe`가 들어갑니다.
- `ctx.invoke`와 도구 결과는 float로 정확히 담을 수 없는 숫자 리터럴(예: `12345678901234567.89`)을 조용히 바꾸지 않고 `UnverifiableValue`로 거부합니다. 금액은 문자열로 보내세요. 정규 직렬화와 digest는 바뀌지 않았습니다.

### 런타임 수명주기

- `Runtime.aclose(drain_seconds=...)`와 `App.aclose(drain_seconds=...)`: 새 run을 즉시 거부(`RuntimeClosed`, FastAPI `503`)하고 진행 중인 run을 기다린 뒤 저널과 감사 sink를 닫습니다. 인자가 없으면 이전처럼 즉시 닫습니다. `App.aclose`는 이제 런타임을 먼저 닫고 provider 연결을 닫습니다.
- `aclose`가 동시에 불리면 진행 중인 drain이 끝난 뒤에 자원을 닫습니다.
- `Runtime.health()`와 `RuntimeHealth.ready`, `motif-agent check --live`(준비되지 않으면 exit 5). 파일 기반 감사 sink는 쓸 수 있는 경로인지도 확인합니다. `--live` 없이 `--posture secure` 검사가 통과하면 저장소에 접속하지 않았다는 안내를 stderr에 출력합니다.
- `App.provider(..., transport=...)`로 넘긴 transport는 앱이 닫지 않습니다. 앱이 만든 연결만, 한 번만 닫습니다.

### 보안과 정책

- `StaticDirectory(tenants={tenant: grants, SHARED_TENANT: shared})`로 tenant별 권한을 둡니다. 디렉터리는 선택적으로 `permissions_for(ref, tenant_id)`를 구현할 수 있고, 모든 권한 검사가 요청의 tenant로 이를 호출합니다. tenant를 모르는 디렉터리는 모든 tenant에 같은 권한을 주며, `security_report()`가 이를 알립니다.
- `PolicyHolder.offer`는 결합된 런타임에 검증기가 없는 차원을 요구하는 번들을 활성화 전에 거부합니다(`BundleRejection.INVALID_POLICY`, 차원 이름 포함). 이전 번들이 계속 쓰입니다. 이미 활성인 번들을 다시 제출하면 아무 일도 하지 않습니다(재시작 시 rollback 거부가 나던 문제). 단조성과 완화 승인 규칙은 그대로입니다. `PolicyHolder`의 `clock`은 생략하면 시스템 시계를 씁니다.
- `require_secure_posture(app_or_runtime)`: 자세가 SECURE가 아니거나 약화된 보호가 있으면 시작을 거부합니다. 서버 프로세스나 `MOTIF_ENV=prod` 같은 환경에서 개발 런타임을 만들면 `SdkWarning`을 냅니다.

### 관측과 재현

- `observe`는 명시적으로 켰을 때만 인자와 반환값을 기록합니다(이전 기본값은 기록). 기록되는 본문은 base64를 풀어 `redact`를 적용한 뒤 기록되고, 텍스트가 아닌 본문, 허용 목록 밖의 헤더, 자격증명 같은 query 값은 기록되지 않습니다. `redact`가 실패하면 원문 대신 `[withheld: redaction failed]`가 남습니다. Recorder의 오류 텍스트에도 같은 redaction이 적용됩니다(`Recorder(redact=...)`).
- 녹화는 경로와 호출 순번(호출 시작 시점 기준)을 함께 저장합니다(format 2). 같은 payload를 다른 경로로 보낸 호출이나 동시 호출이 서로의 응답을 받지 않습니다. 경로가 없는 이전 녹화는 `Replayer(legacy_route=...)`로 지정한 한 경로에서만 재생됩니다.
- `VerifiedStream`: `finish()`가 검증을 기다리는 동안 `cancel()`을 호출하면 `finished`로 되돌아가 데이터를 보내던 결함을 고쳤습니다(v0.1.1에도 있었음). 이제 아무것도 쓰지 않고 `StreamOutcome(False, 취소 사유)`를 돌려주며, 쓰는 도중의 취소도 다음 청크부터 쓰기를 멈춥니다. `finish()` 도중의 `feed()`/두 번째 `finish()`는 `StreamClosed`입니다.
- `App.aclose()`: 종료 대기 도중 취소되거나 `drain_seconds`가 잘못돼 런타임이 아직 닫히지 않았다면 provider 연결을 닫지 않습니다. 다시 호출하면 정상 종료합니다. provider 하나의 `aclose` 실패가 나머지 닫기를 막지 않습니다.
- `VerifiedStream`은 UTF-8 문자를 쪼개지 않습니다.

### 개발자 경험

- SECURE 구성에 필요한 이름을 `motif.agent.app`에서 모두 가져옵니다(`PolicyBundle`, `PolicyHolder`, `PolicyLayer`, `StaticDirectory`, `Permission`, `FileEffectJournal`, `PostgresEffectJournal`, `JsonlAuditSink`, `Ed25519Signer` 등). 선택 의존성이 필요한 이름은 처음 쓸 때 불러옵니다. `MediationDenied`, `EffectCertainty`, `EffectRecordExists`는 `motif.agent.sdk`에서 가져옵니다.
- 블록의 오류 클래스(`GenerationInvalid`, `ExtractionInvalid` 등)는 모두 `motif.agent.blocks.BlockInvalid`를 상속합니다. 모든 표준 블록에 같은 계약 테스트가 적용됩니다.
- OpenAI provider가 블록의 `response_schema`를 system 지시와 `response_format`으로 전달합니다. 직접 지정한 `response_format`은 그대로 둡니다.

### 깨지는 변경

- 이번 후속 작업에서 동작이 바뀐 것: `observe`의 기본 기록 해제, FastAPI의 효과 뒤 감사 실패 상태 코드(`503` → `502`), 정밀도를 잃는 숫자 거부, 경로 없는 이전 녹화의 재생 제한, `App.aclose`가 주입받은 transport를 닫지 않음, 명시적 `effect_id`의 `#` 거부. 위 각 절을 보세요.

- SECURE posture의 run은 기본 principal(`local-user`, `local-tenant`)을 거부합니다(`SecurityConfigurationError`).
  - 해당 입구: `app.arun`, `app.run`, `runtime.run`, `ExecutionRequest`, `OutputGate.check`, `OutputGate.acheck`
  - 할 일: 호출자의 `PrincipalContext`를 넘깁니다. backend는 run 기록을 저장하기 전에 거부합니다.
- `motif.agent.ext.integrations.fastapi.install`은 SECURE 런타임을 `principal=` 없이 받으면 거부합니다.
- `MOTIF_ENV=production`이면 DEVELOPMENT posture의 런타임은 만들 때 모두 거부됩니다.
  - 해당 경로: `App.development()`, `Runtime.development()`, `Runtime.local(security=SecurityConfig.development())`, `runtime=` 없는 `OutputGate`
  - 할 일: 운영에서는 SECURE 런타임을 만들어 `OutputGate(runtime=...)`로 넘깁니다.
- 일시중지된 run의 run id를 다시 쓰면 `RunIdActive`(FastAPI에서 409)입니다. 이전에는 일반 `SdkError`(500)였습니다.
- `App`의 `runtime_options`, `security_options` 이름 오류는 첫 실행이 아니라 `App`을 만들 때 납니다.
- UTF-8로 인코딩할 수 없는 문자열이 든 감사 이벤트는 만들 때 `AuditRecordInvalid`로 거부됩니다.

### Lease fencing

- `PostgresEffectJournal`이 디스패치 기한(`max_dispatch_seconds`, 기본값 `lease_seconds`)을 기록합니다. 기한이 지나기 전에는 다른 레플리카가 회수하지 않고, 재시도와 미적용 확정도 기다립니다.
- 디스패치는 기한 안에 끝나야 합니다. 넘으면 `unknown`이고, 기한이 지난 뒤에는 어댑터를 부르지 않습니다.
- `Operation.effect_id`가 추가되어 어댑터가 외부 멱등 키로 쓸 수 있습니다.
- 이행: 업그레이드 뒤 `create_schema(dsn)`를 한 번 실행합니다. 실행 전에는 해결 방법을 담은 `JournalUnavailable`로 멈춥니다.

### 보안

- `ctx.delegate`로 시작한 자식 run이 부모의 `calls` 범위와 정보 흐름 라벨을 이어받습니다. 자식이 읽은 라벨은 부모에 합쳐집니다.
- 동기 감사 `append`가 awaitable을 돌려주면 기록 실패로 처리합니다. fail_closed에서는 작업을 거부합니다.
- 정책 변경을 기록하지 못하면 fail_closed에서 이후 감사 이벤트를 거부해 release가 `audit_unavailable`로 막힙니다.
- `@observe`가 활성 `OtelBridge`의 `redact`를 함께 적용합니다.

- `HumanReviewVerifier`는 run의 principal과 같은 요청자·테넌트의 승인만 받아들입니다.
- 정책 번들이 바뀌면 이전 번들에서 발급한 Receipt를 다시 검증합니다.
- 위임 증명 발급자 id에 `:`를 쓰면 거부합니다(replay 키 모호성).

### 효과 저널

- 디스패치 뒤 종결 상태를 기록하지 못한 효과는 결과 불명(`ToolOutcomeUnconfirmed`)으로 보고합니다.
- `recover_interrupted`는 실행 중인 run이 없어도 효과를 복구하고, 이 프로세스에서 실행 중인 run은 중단됨으로 표시하지 않습니다.
- 파일 저널의 쓰기를 재진입 락으로 직렬화해 해시 체인 손상을 막습니다.
- Postgres 저널에 대한 변경:
  - 연결에 `lock_timeout`과 `statement_timeout`(lease 갱신 주기)을 설정합니다.
  - 커밋에 실패한 전이는 lease 갱신 대상에서 뺍니다.
  - 동시 복구에서 이미 닫힌 효과는 건너뜁니다.

- fork된 자식에서 부모에 묶인 저널(in-memory, 파일)로는 run 시작 시점에 `JournalUnavailable`로 거부합니다.
- `replace_file`이 rename 뒤 디렉터리를 fsync합니다(outbox offset, 저널 anchor, 상태 파일).

### 실행 생명주기

- `Runtime.aclose()`, `App.aclose()`가 감사 sink, 저널, provider 연결 풀을 닫고 이후 run을 거부합니다. FastAPI 종료가 이를 부릅니다.

- run 종료 대기가 취소되거나 실패해도 `run.failed`를 기록합니다.
- run 자원 정리는 run 점유가 성공한 뒤, 점유를 풀기 전에만 실행합니다.
- MCP 연결 중 취소되면 연결 작업을 멈춥니다.
- provider 연결 풀을 이벤트 루프마다 새로 만듭니다.

### 감사와 관측

- 비동기 감사 sink의 `write_timeout` 기본값이 30초입니다(`None`이면 무제한). JSONL sink의 잠금 대기도 30초가 상한입니다.
- 기록하지 못한 run 종료 이벤트도 `audit.unrecorded=true`를 달고 observer에 전달됩니다.
- `ThreadedAuditSink`를 다시 close하면 내부 sink를 닫습니다. `SqliteAuditSink`는 fork된 자식에서 새 연결을 엽니다.
- bridge 문맥 밖의 `observe`는 가장 엄격한 살아 있는 `OtelBridge` 정책을 따릅니다.
- `OutputGate`의 `GateResult.value`는 검사한 값의 복사본입니다.

### 표준 레시피

- 새 패키지 `motif.agent.recipes`: 블록과 `ctx`만 조합한 `@block` 함수입니다. 결과마다 release할 `value`와 권장 검증기용 `evidence`를 줍니다. 안내는 `docs/recipes.md`, `docs/recipes.ko.md`.
  - `hybrid_search`: 여러 소스 병렬 검색, RRF 융합, 선택적 재순위, 부분 실패·시간 제한(`SearchFailed`, `SourceFailure`)
  - `grounded_rag`: `answer_from_sources`, `answer_from_documents`(인용 검증용 근거를 함께 돌려줌)
  - `document_extraction`: `extract_document`(조각별 병렬 추출, 페이지 위치, 누락·충돌 항목)
  - `slot_filling`: `fill_slots`(여러 턴 슬롯 채우기, 충돌·해석 불가 값은 다시 물음)
  - `safe_sql`: `ask_database`(정책 두 번 검사, 정확한 잘림 판정; `sql` extra 필요)
  - `tool_execution`: `run_tool`(입력·출력 가드레일, 효과 저널, 결과 불명은 `unconfirmed`로 보고)
  - `summarization`: `summarize_document`(조각별 요약과 순서를 지키는 트리 결합)
  - `document_comparison`: `compare_documents`(두 문서의 같은 항목 비교, 문서 추출 재사용)
  - `iterative_refinement`: `revise_until_released`(`revise` 결정의 진단으로 다시 작성)
- 새 표준 블록 `reconcile`과 `ReconciliationVerifier`: 두 레코드 집합을 키로 맞춰 차이를 나열
- 레시피를 만들며 보강한 블록과 SDK
  - `ctx.parallel(*calls, limit=n)`: 동시에 진행하는 호출 수 제한
  - `EntityType(patterns=...)`: 항목에 패턴을 함께 둠
  - `SpanInSourceVerifier(source_field=None)`: `evidence_id`로 근거 문서와 위치를 대조
  - `text_to_sql`: `schema`가 없으면 정책의 테이블과 컬럼을 모델에 알림(이전에는 빈 `{}`)
  - `json_value`와 코어 스냅숏: 실패할 때만 오류 경로를 만듦(출력·오류 메시지는 같음)
  - 레시피가 블록 내부 모듈을 읽지 않도록 공개함: `blocks.extract.FoundBy`, `blocks.rerank.MAX_DOCUMENTS`, `blocks.dispatch_tool.Offered`
  - `answer(prompt=None)`: 다른 모델 블록처럼 `None`이면 기본 지시문을 씀(동작은 같음)
- `SpanInSourceVerifier.verifier_version`이 `"2"`가 되어 이전 버전이 발급한 Receipt는 재사용되지 않습니다.
- `scripts/bench_recipes.py`: 레시피와 블록 직접 조합의 코드량, 호출 수, 지연, 메모리 비교
- `scripts/bench_verification_extended.py`: Grounded RAG 부하 시나리오(정상, 소스 하나 장애) 추가
- `scripts/eval_recipes.py`: 실제 모델로 레시피 품질을 재는 평가 하네스(모델 없이는 하네스만 확인)

### 구조 정리

- CI에서 examples 저장소의 통합 시험 작업(`integration`)을 뺐습니다. `make integration`, `scripts/run_examples.sh`, `EXAMPLES_READ_TOKEN` 비밀 값도 더는 쓰지 않습니다. 레시피와 블록을 조합한 시나리오는 `make quality`의 `tests/recipes/`가 계속 실행합니다.

- `motif.agent.sdk`, `motif.agent.core`, `motif.agent.ext`를 책임별 하위 패키지로 나눴습니다. **모듈 경로를 직접 import하는 코드는 아래 표대로 바꿔야 합니다.** `from motif.agent.sdk import ...`, `from motif.agent import App`, 블록·레시피 경로는 그대로입니다. 오류 메시지 앞의 경로도 새 파일을 가리킵니다(예: `sdk/execution/runtime.py: ...`).
  - `core`: `mediation/`(커널, 권한, 주체, 승인, 환경, 라벨), `assurance/`(Receipt, 송출, 등록, 근거), `policy/`(레이어, 번들, 정책 상태), `runs/`(실행 식별, 생명주기, fork, offload, 시계). `audit`, `digest`, `effects`, `signing`은 그대로입니다.
  - `sdk`: `execution/`, `agents/`, `release/`, `security/`, `audit/`. `basic`, `errors`, `failures`, `testing`은 그대로입니다.
  - `ext`: `audit/`, `storage/`, `replay/`, `analysis/`, `integrations/`(providers 포함), `trust/`. `fileio`는 그대로입니다.

<details>
<summary>모듈 경로 이전표</summary>

| 이전 경로 | 새 경로 |
|---|---|
| `motif.agent.core.authorization` | `motif.agent.core.mediation.authorization` |
| `motif.agent.core.bundle` | `motif.agent.core.policy.bundle` |
| `motif.agent.core.clock` | `motif.agent.core.runs.clock` |
| `motif.agent.core.environment` | `motif.agent.core.mediation.environment` |
| `motif.agent.core.evidence` | `motif.agent.core.assurance.evidence` |
| `motif.agent.core.forking` | `motif.agent.core.runs.forking` |
| `motif.agent.core.genesis` | `motif.agent.core.policy.genesis` |
| `motif.agent.core.kernel` | `motif.agent.core.mediation.kernel` |
| `motif.agent.core.labels` | `motif.agent.core.mediation.labels` |
| `motif.agent.core.offload` | `motif.agent.core.runs.offload` |
| `motif.agent.core.permission` | `motif.agent.core.mediation.permission` |
| `motif.agent.core.permission_value` | `motif.agent.core.mediation.permission_value` |
| `motif.agent.core.policy` | `motif.agent.core.policy.layers` |
| `motif.agent.core.principal` | `motif.agent.core.mediation.principal` |
| `motif.agent.core.receipt` | `motif.agent.core.assurance.receipt` |
| `motif.agent.core.registry` | `motif.agent.core.assurance.registry` |
| `motif.agent.core.release` | `motif.agent.core.assurance.release` |
| `motif.agent.core.run_identity` | `motif.agent.core.runs.run_identity` |
| `motif.agent.core.run_lifecycle` | `motif.agent.core.runs.run_lifecycle` |
| `motif.agent.ext.analyzer` | `motif.agent.ext.analysis.analyzer` |
| `motif.agent.ext.analyzer_calls` | `motif.agent.ext.analysis.calls` |
| `motif.agent.ext.analyzer_facts` | `motif.agent.ext.analysis.facts` |
| `motif.agent.ext.analyzer_flow` | `motif.agent.ext.analysis.flow` |
| `motif.agent.ext.asymmetric` | `motif.agent.ext.trust.asymmetric` |
| `motif.agent.ext.audit_async` | `motif.agent.ext.audit.asynchronous` |
| `motif.agent.ext.audit_jsonl` | `motif.agent.ext.audit.jsonl` |
| `motif.agent.ext.audit_outbox` | `motif.agent.ext.audit.outbox` |
| `motif.agent.ext.audit_sqlite` | `motif.agent.ext.audit.sqlite` |
| `motif.agent.ext.authoring` | `motif.agent.ext.trust.authoring` |
| `motif.agent.ext.chainlog` | `motif.agent.ext.storage.chainlog` |
| `motif.agent.ext.effects_postgres` | `motif.agent.ext.storage.postgres` |
| `motif.agent.ext.fastapi` | `motif.agent.ext.integrations.fastapi` |
| `motif.agent.ext.human_review` | `motif.agent.ext.trust.human_review` |
| `motif.agent.ext.langchain` | `motif.agent.ext.integrations.langchain` |
| `motif.agent.ext.mcp` | `motif.agent.ext.integrations.mcp` |
| `motif.agent.ext.otel` | `motif.agent.ext.integrations.otel` |
| `motif.agent.ext.persistence` | `motif.agent.ext.storage.persistence` |
| `motif.agent.ext.replay` | `motif.agent.ext.replay.recording` |
| `motif.agent.ext.replay_guard` | `motif.agent.ext.replay.guard` |
| `motif.agent.ext.state_log` | `motif.agent.ext.storage.state_log` |
| `motif.agent.sdk._run_lifecycle` | `motif.agent.sdk.execution.lifecycle` |
| `motif.agent.sdk.adapters` | `motif.agent.sdk.execution.adapters` |
| `motif.agent.sdk.agent_calls` | `motif.agent.sdk.agents.agent_calls` |
| `motif.agent.sdk.analysis` | `motif.agent.sdk.execution.analysis` |
| `motif.agent.sdk.audit` | `motif.agent.sdk.audit.emitter` |
| `motif.agent.sdk.authoring` | `motif.agent.sdk.security.signing` |
| `motif.agent.sdk.backend` | `motif.agent.sdk.execution.backend` |
| `motif.agent.sdk.context` | `motif.agent.sdk.execution.context` |
| `motif.agent.sdk.decorators` | `motif.agent.sdk.agents.decorators` |
| `motif.agent.sdk.delegation` | `motif.agent.sdk.agents.delegation` |
| `motif.agent.sdk.development` | `motif.agent.sdk.execution.development` |
| `motif.agent.sdk.gate` | `motif.agent.sdk.release.gate` |
| `motif.agent.sdk.limits` | `motif.agent.sdk.execution.limits` |
| `motif.agent.sdk.nodes` | `motif.agent.sdk.agents.nodes` |
| `motif.agent.sdk.observation` | `motif.agent.sdk.audit.observation` |
| `motif.agent.sdk.parallel` | `motif.agent.sdk.execution.parallel` |
| `motif.agent.sdk.policy_scope` | `motif.agent.sdk.agents.policy_scope` |
| `motif.agent.sdk.runtime` | `motif.agent.sdk.execution.runtime` |
| `motif.agent.sdk.scopes` | `motif.agent.sdk.execution.scopes` |
| `motif.agent.sdk.security` | `motif.agent.sdk.security.config` |
| `motif.agent.sdk.security_report` | `motif.agent.sdk.security.report` |
| `motif.agent.sdk.streaming` | `motif.agent.sdk.release.streaming` |
| `motif.agent.sdk.tool_keys` | `motif.agent.sdk.agents.tool_keys` |
| `motif.agent.sdk.verification` | `motif.agent.sdk.release.verification` |
| `motif.agent.sdk.verifier_shape` | `motif.agent.sdk.agents.verifier_shape` |
| `motif.agent.ext.providers.*` | `motif.agent.ext.integrations.providers.*` |

</details>


- 루트에 흩어져 있던 App 계층(`app.py`, `app_*.py`, `module.py`)을 `motif.agent.app` 패키지로 모았습니다. `from motif.agent import App, Module`과 `motif.agent.app`의 공개 이름은 그대로입니다. 내부 모듈 경로는 `motif.agent.app.build`, `.checks`, `.http`, `.posture`, `.registry`, `.trace`, `.module`로 바뀌었고, 오류 메시지 앞의 경로도 새 파일을 가리킵니다(예: `app/application.py: arun: ...`).
- 시험을 `src`와 같은 패키지 단위로 나눴습니다: `tests/{app,blocks,bridge,core,devtools,ext,recipes,sdk}/`, 저장소 단위 시험은 `tests/project/`. 공용 fake와 support 모듈은 `tests/` 바로 아래에 둡니다.
- `blocks/text_to_sql`은 `vocabulary.py`(문법 표), `policy.py`(정책 검사), `service.py`(모델 호출)로, `ext/analysis/facts.py`는 `analyzer_flow.py`, `analyzer_calls.py`로 나뉘었습니다. `call_graph_facts`, `call_sites_from_source`, `CallSite`는 `motif.agent.ext.analysis.calls`에서 가져옵니다.

### 호환성

- main에서 들어온 표준 블록 보강(PR #12, #13)은 공개 API를 깨지 않습니다.
  - 기본값이 있는 인자 추가: `classify_batch(batch_size=)`, `merge_ranked(weights=)`, `structured_output`, `text_to_sql`, `verifier`, `MediationDenied(detail=)`
  - 필수 인자에 기본값이 생김: `CitationVerifier(documents=)`, `GroundingVerifier(prompt=)`, `model_check(prompt=)`
  - 새 공개 모듈: `blocks`, `blocks.answer`, `blocks.chunk`, `blocks.pack_context`

- v0.1.1이 쓴 파일 저널과 JSONL 감사 로그를 읽고 복구할 수 있습니다(`tests/project/test_data_compatibility.py`).
- 동시 쓰기를 묶은 저널 batch 기록은 v0.1.1이 열지 못합니다. 롤백할 수 있어야 하면 `FileEffectJournal(max_batch=1)`을 씁니다.
