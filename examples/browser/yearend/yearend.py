# ruff: noqa: E501
import json
import re
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from tystio.agent.devtools.app import AgentApp
from tystio.agent.sdk import (
    AuditEvent,
    Context,
    Diagnostic,
    ReleaseResult,
    Runtime,
    Snapshot,
    Verdict,
    VerificationResult,
    agent,
    block,
    verifier,
)

TAX_YEAR = 2025
CITED = "tax.citation"
AMOUNT = "tax.amount"
NO_RRN = "tax.no_rrn"
BUGS = ("rate", "cite", "pii")
RRN = re.compile(r"\d{6}\s*-?\s*[1-8]\d{6}")
STATUTES_PATH = Path(__file__).with_name("statutes.json")

Json = dict[str, Any]


@dataclass(frozen=True)
class Dependent:
    relation: str
    age: int
    income: int


@dataclass(frozen=True)
class Profile:
    gross_pay: int
    other_deductions: int = 0
    rent_paid: int = 0
    homeless_householder: bool = False
    medical_general: int = 0
    medical_special: int = 0
    pension_savings: int = 0
    pension_irp: int = 0
    dependents: tuple[Dependent, ...] = ()
    note: str = ""

    @classmethod
    def from_json(cls, data: Mapping[str, Any]) -> "Profile":
        people = tuple(
            Dependent(str(d["relation"]), int(d["age"]), int(d["income"]))
            for d in data.get("dependents", ())
        )
        return cls(
            gross_pay=int(data["gross_pay"]),
            other_deductions=int(data.get("other_deductions", 0)),
            rent_paid=int(data.get("rent_paid", 0)),
            homeless_householder=bool(data.get("homeless_householder", False)),
            medical_general=int(data.get("medical_general", 0)),
            medical_special=int(data.get("medical_special", 0)),
            pension_savings=int(data.get("pension_savings", 0)),
            pension_irp=int(data.get("pension_irp", 0)),
            dependents=people,
            note=str(data.get("note", "")),
        )

    def to_json(self) -> Json:
        return {
            "gross_pay": self.gross_pay,
            "other_deductions": self.other_deductions,
            "rent_paid": self.rent_paid,
            "homeless_householder": self.homeless_householder,
            "medical_general": self.medical_general,
            "medical_special": self.medical_special,
            "pension_savings": self.pension_savings,
            "pension_irp": self.pension_irp,
            "dependents": [
                {"relation": d.relation, "age": d.age, "income": d.income} for d in self.dependents
            ],
        }


def load_statutes(path: Path = STATUTES_PATH) -> list[Json]:
    data: list[Json] = json.loads(path.read_text(encoding="utf-8"))
    return data


ENGINE = {
    "rent_rate_low": 0.17,
    "rent_rate": 0.15,
    "rent_limit": 10_000_000,
    "rent_pay_limit": 80_000_000,
    "low_pay": 55_000_000,
    "medical_floor": 0.03,
    "medical_general_limit": 7_000_000,
    "medical_rate": 0.15,
    "savings_limit": 6_000_000,
    "pension_limit": 9_000_000,
    "pension_rate_low": 0.15,
    "pension_rate": 0.12,
    "person": 1_500_000,
}

WAGE_STEPS = (
    (5_000_000, 0, 0.70, 0),
    (15_000_000, 3_500_000, 0.40, 5_000_000),
    (45_000_000, 7_500_000, 0.15, 15_000_000),
    (100_000_000, 12_000_000, 0.05, 45_000_000),
    (None, 14_750_000, 0.02, 100_000_000),
)
BRACKETS = (
    (14_000_000, 0, 0.06, 0),
    (50_000_000, 840_000, 0.15, 14_000_000),
    (88_000_000, 6_240_000, 0.24, 50_000_000),
    (150_000_000, 15_360_000, 0.35, 88_000_000),
    (300_000_000, 37_060_000, 0.38, 150_000_000),
    (500_000_000, 94_060_000, 0.40, 300_000_000),
    (1_000_000_000, 174_060_000, 0.42, 500_000_000),
    (None, 384_060_000, 0.45, 1_000_000_000),
)


def _engine_stepped(value: int, steps: Sequence[Sequence[Any]]) -> int:
    for upper, base, rate, start in steps:
        if upper is None or value <= upper:
            return int(base + (value - start) * rate)
    raise ValueError(
        "examples/browser/yearend/yearend.py: steps: the last step must have no upper bound"
    )


def _engine_wage_credit(gross: int, computed: int) -> int:
    credit = (
        int(computed * 0.55)
        if computed <= 1_300_000
        else int(715_000 + (computed - 1_300_000) * 0.30)
    )
    if gross <= 33_000_000:
        cap = 740_000
    elif gross <= 70_000_000:
        cap = max(740_000 - int((gross - 33_000_000) * 0.008), 660_000)
    elif gross <= 120_000_000:
        cap = max(660_000 - (gross - 70_000_000) // 2, 500_000)
    else:
        cap = max(500_000 - (gross - 120_000_000) // 2, 200_000)
    return min(credit, cap)


def _engine_determined(profile: Profile, people: int) -> int:
    wage = min(_engine_stepped(profile.gross_pay, WAGE_STEPS), 20_000_000)
    person = int(ENGINE["person"])
    base = profile.gross_pay - wage - person * (1 + people) - profile.other_deductions
    computed = _engine_stepped(max(base, 0), BRACKETS)
    return max(computed - _engine_wage_credit(profile.gross_pay, computed), 0)


def _eligible(d: Dependent) -> bool:
    if d.income > 1_000_000:
        return False
    if d.relation == "배우자":
        return True
    if d.relation == "부모":
        return d.age >= 60
    if d.relation == "자녀":
        return d.age <= 20
    if d.relation == "형제자매":
        return d.age <= 20 or d.age >= 60
    return False


def propose(profile: Profile) -> list[Json]:
    found: list[Json] = []
    gross = profile.gross_pay
    low = gross <= ENGINE["low_pay"]

    if profile.rent_paid and profile.homeless_householder and gross <= ENGINE["rent_pay_limit"]:
        rate = ENGINE["rent_rate_low"] if low else ENGINE["rent_rate"]
        base = min(profile.rent_paid, int(ENGINE["rent_limit"]))
        found.append(
            {
                "id": "rent",
                "title": "월세 세액공제",
                "kind": "credit",
                "base": base,
                "rate": rate,
                "amount": int(base * rate),
                "summary": "간소화 자료에 잘 안 잡히는 항목입니다. 임대차계약서와 이체 내역으로 직접 신청해야 합니다.",
                "citations": [
                    {
                        "statute": "jtc-95-2",
                        "quote": "연 1,000만원을 한도로 그 15%(총급여액 5,500만원 이하이면 17%)를 세액공제한다",
                    }
                ],
            }
        )

    medical = profile.medical_general + profile.medical_special
    floor = int(gross * ENGINE["medical_floor"])
    if medical > floor:
        general_excess = profile.medical_general - floor
        special = profile.medical_special + min(general_excess, 0)
        base = min(max(general_excess, 0), int(ENGINE["medical_general_limit"])) + max(special, 0)
        quote = "의료비 중 총급여액의 3%를 초과하는 금액의 15%를 세액공제한다"
        found.append(
            {
                "id": "medical",
                "title": "의료비 세액공제",
                "kind": "credit",
                "base": base,
                "rate": ENGINE["medical_rate"],
                "amount": int(base * ENGINE["medical_rate"]),
                "summary": f"총급여의 3%인 {floor:,}원을 넘는 의료비가 공제 대상입니다. 안경·콘택트렌즈 구입비처럼 간소화에 빠지는 영수증이 있는지 확인하세요.",
                "citations": [{"statute": "itl-59-4-2", "quote": quote}],
            }
        )

    if profile.pension_savings or profile.pension_irp:
        savings = min(profile.pension_savings, int(ENGINE["savings_limit"]))
        base = min(savings + profile.pension_irp, int(ENGINE["pension_limit"]))
        rate = ENGINE["pension_rate_low"] if low else ENGINE["pension_rate"]
        summary = "연금저축과 IRP 납입액에 대한 공제입니다. 한도까지 남은 금액을 연말 전에 더 넣으면 공제가 늘어납니다."
        found.append(
            {
                "id": "pension",
                "title": "연금계좌 세액공제",
                "kind": "credit",
                "base": base,
                "rate": rate,
                "amount": int(base * rate),
                "summary": summary,
                "citations": [
                    {
                        "statute": "itl-59-3",
                        "quote": "연 900만원을 한도로 하여 그 12%(총급여액 5,500만원 이하이면 15%)를 세액공제한다",
                    }
                ],
            }
        )

    eligible = [d for d in profile.dependents if _eligible(d)]
    if eligible:
        saved = _engine_determined(profile, 0) - _engine_determined(profile, len(eligible))
        found.append(
            {
                "id": "dependents",
                "title": f"부양가족 기본공제 {len(eligible)}명",
                "kind": "deduction",
                "base": int(ENGINE["person"]) * len(eligible),
                "rate": None,
                "amount": saved,
                "people": [d.relation for d in eligible],
                "summary": "회사에 부양가족으로 올리지 않았다면 놓치기 쉬운 항목입니다. 공제 금액에 내 세율이 곱해져 세금이 줄어듭니다.",
                "citations": [
                    {
                        "statute": "itl-50",
                        "quote": "배우자 및 부양가족 1명당 연 150만원을 종합소득금액에서 공제한다",
                    }
                ],
            }
        )
    return found


def _params(statutes: Mapping[str, Json], key: str) -> Json:
    params: Json = statutes[key]["params"]
    return params


def _stepped(value: int, steps: Sequence[Sequence[Any]]) -> int:
    for upper, base, rate, start in steps:
        if upper is None or value <= upper:
            return int(base + (value - start) * rate)
    raise ValueError(
        "examples/browser/yearend/yearend.py: steps: the last step must have no upper bound"
    )


def _wage_credit(statutes: Mapping[str, Json], gross: int, computed: int) -> int:
    p = _params(statutes, "itl-59")
    if computed <= p["pivot"]:
        credit = int(computed * p["low_rate"])
    else:
        credit = int(p["base"] + (computed - p["pivot"]) * p["high_rate"])
    if gross <= 33_000_000:
        cap = 740_000
    elif gross <= 70_000_000:
        cap = max(740_000 - int((gross - 33_000_000) * 8 / 1000), 660_000)
    elif gross <= 120_000_000:
        cap = max(660_000 - (gross - 70_000_000) // 2, 500_000)
    else:
        cap = max(500_000 - (gross - 120_000_000) // 2, 200_000)
    return min(credit, cap)


def determined_tax(statutes: Mapping[str, Json], profile: Profile, people: int) -> int:
    wage_p = _params(statutes, "itl-47")
    wage = min(_stepped(profile.gross_pay, wage_p["steps"]), wage_p["cap"])
    person = _params(statutes, "itl-50")["amount"]
    base = profile.gross_pay - wage - person * (1 + people) - profile.other_deductions
    computed = _stepped(max(base, 0), _params(statutes, "itl-55")["brackets"])
    return max(computed - _wage_credit(statutes, profile.gross_pay, computed), 0)


def eligible_count(statutes: Mapping[str, Json], profile: Profile) -> int:
    p = _params(statutes, "itl-50")
    count = 0
    for d in profile.dependents:
        if d.income > p["income_limit"]:
            continue
        ok = {
            "배우자": True,
            "부모": d.age >= p["parent_age"],
            "자녀": d.age <= p["child_age"],
            "형제자매": d.age <= p["sibling_young"] or d.age >= p["sibling_old"],
        }.get(d.relation, False)
        count += 1 if ok else 0
    return count


def expected_amount(statutes: Mapping[str, Json], profile: Profile, item: str) -> int | None:
    gross = profile.gross_pay
    if item == "rent":
        p = _params(statutes, "jtc-95-2")
        if not (profile.rent_paid and profile.homeless_householder and gross <= p["pay_limit"]):
            return None
        rate = p["rate_low_income"] if gross <= p["low_income_pay"] else p["rate"]
        return int(min(profile.rent_paid, p["limit"]) * rate)
    if item == "medical":
        p = _params(statutes, "itl-59-4-2")
        floor = int(gross * p["floor_rate"])
        general = profile.medical_general - floor
        remaining = max(-general, 0)
        base = min(max(general, 0), p["general_limit"]) + max(
            profile.medical_special - remaining, 0
        )
        return int(base * p["rate"]) if base > 0 else None
    if item == "pension":
        p = _params(statutes, "itl-59-3")
        base = min(
            min(profile.pension_savings, p["savings_limit"]) + profile.pension_irp, p["total_limit"]
        )
        rate = p["rate_low_income"] if gross <= p["low_income_pay"] else p["rate"]
        return int(base * rate) if base > 0 else None
    if item == "dependents":
        n = eligible_count(statutes, profile)
        if n == 0:
            return None
        return determined_tax(statutes, profile, 0) - determined_tax(statutes, profile, n)
    return None


def _split(evidence: Sequence[Snapshot]) -> tuple[dict[str, Json], Profile | None]:
    statutes: dict[str, Json] = {}
    profile: Profile | None = None
    for item in evidence:
        data = json.loads(item.content)
        if isinstance(data, dict) and data.get("kind") == "statute":
            statutes[data["id"]] = data
        elif isinstance(data, dict) and data.get("kind") == "profile":
            profile = Profile.from_json(data["profile"])
    return statutes, profile


@verifier(CITED, verifier_id="statute-quote")
def statute_quote(candidate: Snapshot, evidence: Sequence[Snapshot]) -> VerificationResult:
    finding = json.loads(candidate.content)
    statutes, _ = _split(evidence)
    citations = finding.get("citations") or []
    problems = []
    for c in citations:
        source = statutes.get(c.get("statute", ""))
        if source is None:
            problems.append(Diagnostic("unknown_statute", c.get("statute", ""), ""))
        elif c.get("quote", "") not in source["text"]:
            problems.append(Diagnostic("quote_mismatch", c["statute"], c.get("quote", "")))
    if not citations:
        problems.append(Diagnostic("no_citation", finding.get("id", ""), ""))
    return VerificationResult(Verdict.FAIL if problems else Verdict.PASS, tuple(problems))


@verifier(AMOUNT, verifier_id="recompute")
def recompute(candidate: Snapshot, evidence: Sequence[Snapshot]) -> VerificationResult:
    finding = json.loads(candidate.content)
    statutes, profile = _split(evidence)
    if profile is None:
        return VerificationResult(Verdict.FAIL, (Diagnostic("no_profile", "", ""),))
    expected = expected_amount(statutes, profile, finding.get("id", ""))
    claimed = finding.get("amount")
    if expected is None or claimed != expected:
        detail = f"claimed {claimed}, expected {expected}"
        return VerificationResult(
            Verdict.FAIL, (Diagnostic("amount_mismatch", finding.get("id", ""), detail),)
        )
    return VerificationResult(Verdict.PASS)


@verifier(NO_RRN, verifier_id="rrn-free")
def rrn_free(candidate: Snapshot, evidence: Sequence[Snapshot]) -> VerificationResult:
    raw = candidate.content
    text = raw.decode("utf-8") if isinstance(raw, bytes) else str(raw)
    if RRN.search(text):
        return VerificationResult(Verdict.FAIL, (Diagnostic("rrn_exposed", "summary", ""),))
    return VerificationResult(Verdict.PASS)


@dataclass
class Report:
    findings: list[Json] = field(default_factory=list)
    summary: Json = field(default_factory=dict)

    def to_json(self) -> Json:
        return {"findings": self.findings, "summary": self.summary}


def summarize(statutes: Mapping[str, Json], profile: Profile, released: Sequence[Json]) -> Json:
    by_id = {f["id"]: f["amount"] for f in released}
    special = by_id.get("rent", 0) + by_id.get("medical", 0)
    standard = _params(statutes, "itl-59-4-9")["amount"]
    use_standard = special < standard
    credits = (standard if use_standard else special) + by_id.get("pension", 0)
    people = eligible_count(statutes, profile) if "dependents" in by_id else 0
    before = determined_tax(statutes, profile, 0)
    after_deduction = determined_tax(statutes, profile, people)
    final = max(after_deduction - credits, 0)
    saved = before - final
    return {
        "tax_year": TAX_YEAR,
        "determined_before": before,
        "determined_after": final,
        "saved": saved,
        "saved_with_local": int(saved * 1.1),
        "use_standard_credit": use_standard,
        "standard_credit": standard,
        "capped": after_deduction < credits,
    }


ENGINE_MODEL = "deduction-engine"


def evidence_for(profile: Profile) -> list[Any]:
    evidence: list[Any] = [{"kind": "statute", **s} for s in load_statutes()]
    evidence.append({"kind": "profile", "profile": profile.to_json()})
    return evidence


@block(role="propose deductions and their tax effect from the profile")
async def propose_deductions(ctx: Context, profile: dict[str, Any]) -> list[Json]:
    draft: Json = await ctx.model(ENGINE_MODEL, {"profile": profile})
    findings: list[Json] = draft["findings"]
    return findings


@agent(requires=[CITED, AMOUNT, NO_RRN])
async def find_deductions(
    ctx: Context, profile: dict[str, Any]
) -> list[tuple[Json, ReleaseResult]]:
    evidence = evidence_for(Profile.from_json(profile))
    findings = await propose_deductions(ctx, profile)
    return [(finding, await ctx.release(finding, evidence=evidence)) for finding in findings]


AGENTS: dict[str, Callable[..., Awaitable[Any]]] = {"find_deductions": find_deductions}


class AuditLog:
    def __init__(self) -> None:
        self.events: list[Json] = []

    def append(self, event: AuditEvent) -> None:
        self.events.append(
            {
                "at": event.timestamp.isoformat(timespec="milliseconds"),
                "type": event.event_type.value,
                "run": event.run_id,
                "agent": event.agent_id,
                "node": event.node_id,
                "operation": event.operation_id,
                "parent": event.parent_operation_id,
                "target": event.target,
                "decision": event.decision,
                "reason": event.reason_code,
                "attributes": dict(event.attributes),
            }
        )


Ask = Callable[[str, str], Awaitable[str]]
ITEMS = ("rent", "medical", "pension", "dependents")


def parse_json(text: str) -> Json:
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end < start:
            raise ValueError(
                "examples/browser/yearend/yearend.py: reply: holds no JSON object"
            ) from None
        value = json.loads(text[start : end + 1])
    if not isinstance(value, dict):
        raise ValueError("examples/browser/yearend/yearend.py: reply: is not a JSON object")
    return value


def normalize_findings(raw: Mapping[str, Any]) -> list[Json]:
    found: list[Json] = []
    for item in raw.get("findings") or []:
        if not isinstance(item, Mapping) or item.get("id") not in ITEMS:
            continue
        rate = item.get("rate")
        found.append(
            {
                "id": item["id"],
                "title": str(item.get("title", "")),
                "kind": "deduction" if item["id"] == "dependents" else "credit",
                "base": int(item.get("base") or 0),
                "rate": float(rate) if isinstance(rate, int | float) else None,
                "amount": int(item.get("amount") or 0),
                "summary": str(item.get("summary", "")),
                "citations": [
                    {"statute": str(c.get("statute", "")), "quote": str(c.get("quote", ""))}
                    for c in item.get("citations") or []
                    if isinstance(c, Mapping)
                ],
                "engine": "claude",
            }
        )
    return found


def deduction_prompt(profile: Profile) -> str:
    statutes = "\n\n".join(
        f"[{s['id']}] {s['law']} {s['article']} {s['title']}:\n{s['text']}" for s in load_statutes()
    )
    facts = json.dumps(profile.to_json(), ensure_ascii=False)
    return f"""당신은 연말정산 에이전트의 공제 판단 엔진입니다. {TAX_YEAR}년 귀속 근로소득자의 정보를 보고, 아래 네 가지 공제 중 받을 수 있는 것을 찾아 세금이 얼마나 줄어드는지 계산하세요: 월세 세액공제(rent), 의료비 세액공제(medical), 연금계좌 세액공제(pension), 부양가족 기본공제(dependents).

답은 사람에게 보이기 전에 검사됩니다. 인용문은 아래 조문 텍스트에 글자 그대로 있어야 하고, 금액은 조문의 수치로 따로 다시 계산해 1원이라도 다르면 막힙니다. 정확하게 답하세요.

근로자 정보(금액 단위는 원):
{facts}

조문(요지):
{statutes}

계산 규칙:
- 월세(rent): 무주택 세대주이고 총급여 8,000만원 이하일 때만. base = min(월세, 1,000만원), rate = 총급여 5,500만원 이하면 0.17, 아니면 0.15, amount = floor(base × rate).
- 의료비(medical): 바닥 = floor(총급여 × 0.03). 일반 의료비에서 바닥을 먼저 빼고, 남는 바닥이 있으면 본인 등 의료비에서 뺍니다. base = min(max(일반 − 바닥, 0), 700만원) + max(본인 등 − 남은 바닥, 0). base > 0일 때만. rate 0.15, amount = floor(base × 0.15).
- 연금(pension): base = min(min(연금저축, 600만원) + IRP, 900만원), rate = 총급여 5,500만원 이하면 0.15, 아니면 0.12, amount = floor(base × rate).
- 부양가족(dependents): 연간 소득금액 100만원 이하이고, 배우자는 나이 무관, 부모는 60세 이상, 자녀는 20세 이하, 형제자매는 20세 이하 또는 60세 이상. base = 150만원 × 대상 인원, rate는 null. amount는 반드시 dependent_tax_effect 도구로 구하세요.
- 곱셈과 나눗셈은 calculate 도구로 확인하세요. 해당하지 않는 항목은 넣지 마세요.

JSON 객체 하나만 답하세요:
{{"findings": [{{"id": "rent" | "medical" | "pension" | "dependents", "title": "<예: 월세 세액공제>", "base": <정수>, "rate": <소수 또는 null>, "amount": <정수, 줄어드는 세금(원)>, "summary": "<근로자에게 주는 한두 문장 설명>", "citations": [{{"statute": "<조문 id>", "quote": "<그 조문 텍스트에서 그대로 복사한 10~40자>"}}]}}]}}"""


def dependent_tax_effect(profile_data: Mapping[str, Any], count: int) -> int:
    statutes = {s["id"]: s for s in load_statutes()}
    profile = Profile.from_json(profile_data)
    return determined_tax(statutes, profile, 0) - determined_tax(
        statutes, profile, max(int(count), 0)
    )


def tamper_findings(findings: list[Json], bugs: frozenset[str], note: str) -> list[Json]:
    out = []
    for finding in findings:
        f = {**finding, "citations": [dict(c) for c in finding.get("citations", [])]}
        if "rate" in bugs and f["id"] == "rent":
            f["rate"] = 0.20
            f["amount"] = int(f["base"] * 0.20)
        if "cite" in bugs and f["id"] == "medical" and f["citations"]:
            f["citations"][0]["quote"] = "의료비는 전액을 세액공제한다"
        if "pii" in bugs and f["id"] == "pension" and note:
            f["summary"] = f"{f['summary']} (원본 메모: {note})"
        out.append(f)
    return out


def browser_ask() -> Ask:
    from js import tystioAsk  # type: ignore[import-not-found]

    async def ask(prompt: str, tools: str) -> str:
        return str(await tystioAsk(prompt, tools))

    return ask


def make_runtime(bugs: Sequence[str], log: AuditLog, ask: Ask | None = None) -> Runtime:
    active = frozenset(b for b in bugs if b in BUGS)

    async def engine(request: Json) -> Json:
        profile = Profile.from_json(request["profile"])
        if ask is None:
            findings = [{**f, "engine": "rules"} for f in propose(profile)]
        else:
            findings = normalize_findings(
                parse_json(await ask(deduction_prompt(profile), "yearend"))
            )
        return {"findings": tamper_findings(findings, active, profile.note)}

    return Runtime.development(
        models={ENGINE_MODEL: engine},
        agents=list(AGENTS.values()),
        verifiers=[statute_quote, recompute, rrn_free],
        audit=log,
    )


def viewer_app() -> AgentApp:
    return AgentApp(runtime=make_runtime((), AuditLog()), agents=list(AGENTS.values()))


def _ask_for(engine: str, ask: Ask | None) -> Ask | None:
    if engine != "claude":
        return None
    return ask if ask is not None else browser_ask()


async def run(
    profile_data: Mapping[str, Any],
    bugs: Sequence[str] = (),
    engine: str = "rules",
    ask: Ask | None = None,
) -> Json:
    profile = Profile.from_json(profile_data)
    statute_map = {s["id"]: s for s in load_statutes()}
    log = AuditLog()
    runtime = make_runtime(bugs, log, _ask_for(engine, ask))
    report = Report()
    error = None
    try:
        async with runtime.run("yearend") as ctx:
            for finding, result in await find_deductions(ctx, dict(profile_data)):
                report.findings.append(
                    {
                        "finding": finding if result.value is None else result.value,
                        "decision": result.decision.value,
                        "reason": result.reason,
                        "diagnostics": [
                            {"code": d.code, "target": d.target, "detail": d.detail}
                            for d in result.diagnostics
                        ],
                        "statutes": [
                            {
                                k: statute_map[c["statute"]][k]
                                for k in ("law", "article", "title", "text", "status")
                            }
                            for c in finding.get("citations", [])
                            if c.get("statute") in statute_map
                        ],
                    }
                )
    except Exception as failure:  # noqa: BLE001 -- any failure is shown on the page instead of the findings
        error = f"{type(failure).__name__}: {failure}"
    finally:
        await runtime.aclose()
    released = [r["finding"] for r in report.findings if r["decision"] == "release"]
    report.summary = summarize(statute_map, profile, released)
    out = report.to_json()
    out["log"] = log.events
    out["engine"] = engine
    if error:
        out["error"] = error
    return out


async def run_agent(
    agent_id: str,
    payload: Mapping[str, Any],
    bugs: Sequence[str] = (),
    *,
    engine: str = "rules",
    ask: Ask | None = None,
) -> Json:
    log = AuditLog()
    response: Json = {
        "run_id": None,
        "status": "error",
        "outcome": None,
        "reason": None,
        "output": None,
        "diagnostics": [],
        "trace_id": None,
        "message": None,
    }
    target = AGENTS.get(agent_id)
    if target is None or not isinstance(payload.get("profile"), Mapping):
        response["message"] = (
            f"Unknown agent {agent_id}" if target is None else "input needs a profile object"
        )
        return {"response": response, "log": log.events}
    runtime = make_runtime(bugs, log, _ask_for(engine, ask))
    try:
        async with runtime.run(f"viewer-{agent_id}") as ctx:
            results = await target(ctx, **payload)
            released = [r.value for _, r in results if r.decision.value == "release"]
            blocked = len(results) - len(released)
            response.update(
                run_id=ctx.run_id,
                status="ok",
                outcome="release" if not blocked else "block",
                reason=f"{len(released)} released, {blocked} blocked",
                output=released,
                diagnostics=[d.code for _, r in results for d in r.diagnostics],
            )
    except Exception as error:  # noqa: BLE001 -- any agent failure becomes the run panel's error message
        response["message"] = f"{type(error).__name__}: {error}"
    finally:
        await runtime.aclose()
    return {"response": response, "log": log.events}


SAMPLE: Json = {
    "gross_pay": 48_000_000,
    "other_deductions": 3_800_000,
    "rent_paid": 6_000_000,
    "homeless_householder": True,
    "medical_general": 2_100_000,
    "medical_special": 0,
    "pension_savings": 3_000_000,
    "pension_irp": 0,
    "dependents": [
        {"relation": "부모", "age": 63, "income": 0},
        {"relation": "형제자매", "age": 25, "income": 0},
    ],
    "note": "홍길동 900101-1234567(예시용 가짜 번호) 2025년 귀속 간소화 자료",
}
