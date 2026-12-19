# ruff: noqa: E501
import json
import math
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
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

CITED = "claim.citation"
AMOUNT = "claim.amount"
LETTER = "letter.consistent"
BUGS = ("overclaim", "cite", "letter")
HERE = Path(__file__).parent

EU = frozenset(
    "AT BE BG HR CY CZ DK EE FI FR DE GR IE IT LV LT LU MT NL PL PT RO SK SI ES SE "
    "RE GP MQ GF YT MF IS NO LI CH".split()
)
UK = frozenset({"GB"})

Json = dict[str, Any]


@dataclass(frozen=True)
class Trip:
    origin: str
    destination: str
    carrier: str
    event: str
    arrival_delay_minutes: int = 0
    notice_days: int = 0
    rerouted: bool = False
    reroute_departs_earlier_minutes: int = 0
    reroute_arrives_later_minutes: int = 0
    passenger: str = ""
    flight: str = ""
    date: str = ""
    booking: str = ""

    @classmethod
    def from_json(cls, data: Mapping[str, Any]) -> "Trip":
        def num(key: str) -> int:
            return int(data.get(key) or 0)

        return cls(
            origin=str(data["origin"]).upper(),
            destination=str(data["destination"]).upper(),
            carrier=str(data.get("carrier", "other")),
            event=str(data.get("event", "delay")),
            arrival_delay_minutes=num("arrival_delay_minutes"),
            notice_days=num("notice_days"),
            rerouted=bool(data.get("rerouted", False)),
            reroute_departs_earlier_minutes=num("reroute_departs_earlier_minutes"),
            reroute_arrives_later_minutes=num("reroute_arrives_later_minutes"),
            passenger=str(data.get("passenger", "")),
            flight=str(data.get("flight", "")).upper(),
            date=str(data.get("date", "")),
            booking=str(data.get("booking", "")).upper(),
        )

    def facts(self) -> Json:
        return {
            "origin": self.origin,
            "destination": self.destination,
            "carrier": self.carrier,
            "event": self.event,
            "arrival_delay_minutes": self.arrival_delay_minutes,
            "notice_days": self.notice_days,
            "rerouted": self.rerouted,
            "reroute_departs_earlier_minutes": self.reroute_departs_earlier_minutes,
            "reroute_arrives_later_minutes": self.reroute_arrives_later_minutes,
        }


def load_rules() -> list[Json]:
    rules: list[Json] = json.loads((HERE / "rules.json").read_text(encoding="utf-8"))
    return rules


def load_airports() -> dict[str, list[Any]]:
    rows: list[list[Any]] = json.loads((HERE / "airports.json").read_text(encoding="utf-8"))
    return {row[0]: row for row in rows}


def _engine_km(a: Sequence[Any], b: Sequence[Any]) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (a[4], a[5], b[4], b[5]))
    h = (
        math.sin((lat2 - lat1) / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    )
    return 2 * 6371.0 * math.asin(math.sqrt(h))


def _engine_regime(origin: str, destination: str, carrier: str) -> str | None:
    if origin in EU:
        return "EU261"
    if origin in UK:
        return "UK261"
    if destination in EU and carrier == "eu":
        return "EU261"
    if destination in UK and carrier in ("eu", "uk"):
        return "UK261"
    if destination in EU and carrier == "uk":
        return "UK261"
    return None


def _engine_qualify(result: Json, trip: Trip, *, eu: bool, prefix: str, limit: int) -> None:
    if trip.event == "delay":
        if trip.arrival_delay_minutes >= 180:
            result["eligible"] = True
            result["reasons"].append(
                f"Arrived {trip.arrival_delay_minutes // 60}h {trip.arrival_delay_minutes % 60:02d}m late at the final destination (3 hours or more)."
            )
            if eu:
                result["citations"].append(
                    {
                        "rule": "sturgeon",
                        "quote": "three hours or more after the arrival time originally scheduled by the air carrier",
                    }
                )
            else:
                result["citations"].append(
                    {
                        "rule": "uk-art6-3",
                        "quote": "In case of a delay of three hours or more in reaching the final destination",
                    }
                )
        else:
            result["reasons"].append(
                "The arrival delay is under 3 hours, so no fixed compensation is due."
            )
    elif trip.event == "cancellation":
        d, early, late = (
            trip.notice_days,
            trip.reroute_departs_earlier_minutes,
            trip.reroute_arrives_later_minutes,
        )
        exempt = (
            d >= 14
            or (trip.rerouted and 7 <= d < 14 and early <= 120 and late < 240)
            or (trip.rerouted and d < 7 and early <= 60 and late < 120)
        )
        result["eligible"] = not exempt
        result["reasons"].append(
            "Told about the cancellation too late, or the replacement flight was too far off schedule."
            if not exempt
            else "The airline gave enough notice or a close enough replacement flight."
        )
        result["citations"].append(
            {
                "rule": f"{prefix}-art5-1c",
                "quote": "they are informed of the cancellation at least two weeks before the scheduled time of departure",
            }
        )
        if not exempt and trip.rerouted and late <= limit:
            result["reduced"] = True
    else:
        result["eligible"] = True
        result["reasons"].append("Denied boarding against your will.")
        result["citations"].append(
            {"rule": f"{prefix}-art4-3", "quote": "compensate them in accordance with Article 7"}
        )


def propose(trip: Trip, airports: Mapping[str, list[Any]]) -> Json:
    a, b = airports[trip.origin], airports[trip.destination]
    km = _engine_km(a, b)
    regime = _engine_regime(a[3], b[3], trip.carrier)
    result: Json = {
        "route": f"{trip.origin}–{trip.destination}",
        "distance_km": round(km),
        "regime": regime,
        "eligible": False,
        "amount": 0,
        "currency": None,
        "reduced": False,
        "reasons": [],
        "citations": [],
    }
    if regime is None:
        result["reasons"].append(
            "Neither EU261 nor UK261 covers this route and airline combination."
        )
        result["citations"].append(
            {
                "rule": "eu-art3-1",
                "quote": "passengers departing from an airport located in the territory of a Member State",
            }
        )
        return result

    eu = regime == "EU261"
    intra = a[3] in (EU if eu else UK) and b[3] in (EU if eu else UK)
    if km <= 1500:
        band, amount, limit = 1, (250 if eu else 220), 120
    elif km <= 3500 or (eu and intra):
        band, amount, limit = 2, (400 if eu else 350), 180
    else:
        band, amount, limit = 3, (600 if eu else 520), 240
    result["currency"] = "EUR" if eu else "GBP"
    prefix = "eu" if eu else "uk"
    result["citations"].append(
        {
            "rule": f"{prefix}-art7-1",
            "quote": {
                1: "EUR 250 for all flights of 1500 kilometres or less",
                2: "EUR 400 for all intra-Community flights of more than 1500 kilometres, and for all other flights between 1500 and 3500 kilometres",
                3: "EUR 600 for all flights not falling under (a) or (b)",
            }[band]
            if eu
            else {
                1: "£220 for all flights of 1500 kilometres or less",
                2: "£350 for all flights between 1500 and 3500 kilometres",
                3: "£520 for all flights not falling under (a) or (b)",
            }[band],
        }
    )

    _engine_qualify(result, trip, eu=eu, prefix=prefix, limit=limit)

    if result["eligible"]:
        result["amount"] = amount // 2 if result["reduced"] else amount
        if result["reduced"]:
            result["citations"].append(
                {
                    "rule": f"{prefix}-art7-2",
                    "quote": "the operating air carrier may reduce the compensation provided for in paragraph 1 by 50 %",
                }
            )
    return result


def write_letter(trip: Trip, claim: Json) -> Json:
    amount = claim["amount"]
    money = f"{'€' if claim['currency'] == 'EUR' else '£'}{amount}"
    law = (
        "Regulation (EC) No 261/2004"
        if claim["regime"] == "EU261"
        else "Regulation (EC) No 261/2004 as it applies in the United Kingdom (UK261)"
    )
    what = {
        "delay": f"arrived {trip.arrival_delay_minutes // 60} hours {trip.arrival_delay_minutes % 60} minutes late at its final destination",
        "cancellation": "was cancelled",
        "denied": "did not carry me because I was denied boarding",
    }[trip.event]
    body = (
        f"Dear Customer Relations,\n\n"
        f"I am claiming compensation under {law} for flight {trip.flight or '[flight number]'} "
        f"from {trip.origin} to {trip.destination} on {trip.date or '[date]'} (booking reference {trip.booking or '[booking reference]'}). "
        f"The flight {what}.\n\n"
        f"The great circle distance of the route is {claim['distance_km']} km, so the compensation due under Article 7 is {money}"
        f"{' (reduced by 50% under Article 7(2) because of the replacement flight)' if claim['reduced'] else ''}.\n\n"
        f"Please pay {money} within 14 days. If you consider that extraordinary circumstances apply, please tell me what they were and send the evidence.\n\n"
        f"Yours faithfully,\n{trip.passenger or '[your name]'}"
    )
    return {"to": "airline", "text": body, "amount": amount, "currency": claim["currency"]}


def great_circle_km(lat1: float, lon1: float, lat2: float, lon2: float, *, radius: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * radius * math.atan2(math.sqrt(h), math.sqrt(1 - h))


def expected_claim(rules: Mapping[str, Json], airports: Mapping[str, Json], trip: Trip) -> Json:
    a, b = airports[trip.origin], airports[trip.destination]
    km = great_circle_km(
        a["lat"],
        a["lon"],
        b["lat"],
        b["lon"],
        radius=rules["eu-art7-4"]["params"]["earth_radius_km"],
    )
    scope = rules["scope"]["params"]
    zones = {"eu_zone": frozenset(scope["eu_zone"]), "uk_zone": frozenset(scope["uk_zone"])}
    regime = next((name for zone, name in scope["departure"] if a["country"] in zones[zone]), None)
    if regime is None:
        regime = next(
            (
                name
                for zone, carriers, name in scope["arrival"]
                if b["country"] in zones[zone] and trip.carrier in carriers
            ),
            None,
        )
    if regime is None:
        return {"regime": None, "amount": 0, "currency": None, "distance_km": round(km)}
    prefix = "eu" if regime == "EU261" else "uk"
    p = rules[f"{prefix}-art7-1"]["params"]
    limits = rules[f"{prefix}-art7-2"]["params"]["reroute_limits"]
    zone = zones[f"{prefix}_zone"]
    intra = a["country"] in zone and b["country"] in zone
    if km <= p["short_km"]:
        amount, limit = p["amounts"][0], limits[0]
    elif km <= p["long_km"] or (p["intra_rule"] and intra):
        amount, limit = p["amounts"][1], limits[1]
    else:
        amount, limit = p["amounts"][2], limits[2]
    eligible, reduced = False, False
    if trip.event == "delay":
        delay_rule = "sturgeon" if regime == "EU261" else "uk-art6-3"
        eligible = trip.arrival_delay_minutes >= rules[delay_rule]["params"]["delay_minutes"]
    elif trip.event == "cancellation":
        c = rules[f"{prefix}-art5-1c"]["params"]
        d = trip.notice_days
        early, late = trip.reroute_departs_earlier_minutes, trip.reroute_arrives_later_minutes
        exempt = (
            d >= c["notice_days"][0]
            or (
                trip.rerouted
                and c["notice_days"][1] <= d < c["notice_days"][0]
                and early <= c["mid"][0]
                and late < c["mid"][1]
            )
            or (
                trip.rerouted
                and d < c["notice_days"][1]
                and early <= c["short"][0]
                and late < c["short"][1]
            )
        )
        eligible = not exempt
        reduced = eligible and trip.rerouted and late <= limit
    elif trip.event == "denied":
        eligible = True
    value = 0 if not eligible else (amount // 2 if reduced else amount)
    return {
        "regime": regime,
        "amount": value,
        "currency": p["currency"],
        "distance_km": round(km),
        "reduced": reduced,
    }


def _evidence(
    evidence: Sequence[Snapshot],
) -> tuple[dict[str, Json], dict[str, Json], Trip | None, Json | None]:
    rules: dict[str, Json] = {}
    airports: dict[str, Json] = {}
    trip: Trip | None = None
    claim: Json | None = None
    for item in evidence:
        data = json.loads(item.content)
        kind = data.get("kind") if isinstance(data, dict) else None
        if kind == "rule":
            rules[data["id"]] = data
        elif kind == "airport":
            airports[data["code"]] = data
        elif kind == "trip":
            trip = Trip.from_json(data["trip"])
        elif kind == "claim":
            claim = data["claim"]
    return rules, airports, trip, claim


@verifier(CITED, verifier_id="regulation-quote")
def regulation_quote(candidate: Snapshot, evidence: Sequence[Snapshot]) -> VerificationResult:
    claim = json.loads(candidate.content)
    rules, _, _, _ = _evidence(evidence)
    problems = []
    for c in claim.get("citations", []):
        rule = rules.get(c.get("rule", ""))
        if rule is None:
            problems.append(Diagnostic("unknown_rule", c.get("rule", ""), ""))
        elif c.get("quote", "") not in rule["text"]:
            problems.append(Diagnostic("quote_mismatch", c["rule"], c.get("quote", "")))
    if not claim.get("citations"):
        problems.append(Diagnostic("no_citation", "", ""))
    return VerificationResult(Verdict.FAIL if problems else Verdict.PASS, tuple(problems))


@verifier(AMOUNT, verifier_id="recompute")
def recompute(candidate: Snapshot, evidence: Sequence[Snapshot]) -> VerificationResult:
    claim = json.loads(candidate.content)
    rules, airports, trip, _ = _evidence(evidence)
    if trip is None:
        return VerificationResult(Verdict.FAIL, (Diagnostic("no_trip", "", ""),))
    want = expected_claim(rules, airports, trip)
    problems = []
    if claim.get("regime") != want["regime"]:
        problems.append(
            Diagnostic("regime_mismatch", "", f"{claim.get('regime')} vs {want['regime']}")
        )
    if claim.get("amount") != want["amount"] or (
        want["amount"] and claim.get("currency") != want["currency"]
    ):
        problems.append(
            Diagnostic(
                "amount_mismatch",
                "",
                f"claimed {claim.get('amount')} {claim.get('currency')}, expected {want['amount']} {want['currency']}",
            )
        )
    if abs(int(claim.get("distance_km", -1)) - want["distance_km"]) > 1:
        problems.append(
            Diagnostic(
                "distance_mismatch",
                "",
                f"claimed {claim.get('distance_km')}, expected {want['distance_km']}",
            )
        )
    return VerificationResult(Verdict.FAIL if problems else Verdict.PASS, tuple(problems))


@verifier(LETTER, verifier_id="letter-matches-claim")
def letter_matches(candidate: Snapshot, evidence: Sequence[Snapshot]) -> VerificationResult:
    letter = json.loads(candidate.content)
    _, _, _, claim = _evidence(evidence)
    if claim is None:
        return VerificationResult(Verdict.FAIL, (Diagnostic("no_released_claim", "", ""),))
    money = f"{'€' if claim['currency'] == 'EUR' else '£'}{claim['amount']}"
    problems = []
    if letter.get("amount") != claim["amount"] or letter.get("currency") != claim["currency"]:
        problems.append(
            Diagnostic(
                "letter_amount", "", f"letter {letter.get('amount')}, verified {claim['amount']}"
            )
        )
    if money not in letter.get("text", ""):
        problems.append(Diagnostic("letter_text", "", f"letter does not state {money}"))
    return VerificationResult(Verdict.FAIL if problems else Verdict.PASS, tuple(problems))


CLAIM_MODEL = "claim-engine"
LETTER_MODEL = "letter-writer"


def evidence_for(trip: Trip) -> list[Any]:
    airports = load_airports()
    evidence: list[Any] = [{"kind": "rule", **r} for r in load_rules()]
    for code in (trip.origin, trip.destination):
        row = airports[code]
        evidence.append(
            {
                "kind": "airport",
                "code": code,
                "name": row[1],
                "country": row[3],
                "lat": row[4],
                "lon": row[5],
            }
        )
    evidence.append({"kind": "trip", "trip": trip.facts()})
    return evidence


@block(role="propose the regulation, great circle distance and amount for a disrupted flight")
async def propose_claim(ctx: Context, trip: dict[str, Any]) -> Json:
    claim: Json = await ctx.model(CLAIM_MODEL, trip)
    return claim


@block(role="write the claim letter for a verified claim")
async def draft_letter(ctx: Context, trip: dict[str, Any], claim: dict[str, Any]) -> Json:
    letter: Json = await ctx.model(LETTER_MODEL, {"trip": trip, "claim": claim})
    return letter


@agent(requires=[CITED, AMOUNT])
async def flight_claim(ctx: Context, trip: dict[str, Any]) -> ReleaseResult:
    facts = Trip.from_json(trip)
    claim = await propose_claim(ctx, facts.facts())
    return await ctx.release(claim, evidence=evidence_for(facts))


@agent(requires=[LETTER])
async def claim_letter(ctx: Context, trip: dict[str, Any], claim: dict[str, Any]) -> ReleaseResult:
    letter = await draft_letter(ctx, trip, claim)
    return await ctx.release(letter, evidence=[{"kind": "claim", "claim": claim}])


AGENTS: dict[str, Callable[..., Awaitable[Any]]] = {
    "flight_claim": flight_claim,
    "claim_letter": claim_letter,
}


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
TOP = {"EUR": 600, "GBP": 520}


def parse_json(text: str) -> Json:
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end < start:
            raise ValueError(
                "examples/browser/flight_claim/flight.py: reply: holds no JSON object"
            ) from None
        value = json.loads(text[start : end + 1])
    if not isinstance(value, dict):
        raise ValueError("examples/browser/flight_claim/flight.py: reply: is not a JSON object")
    return value


def normalize_claim(raw: Mapping[str, Any], trip: Trip) -> Json:
    regime = raw.get("regime") if raw.get("regime") in ("EU261", "UK261") else None
    currency = raw.get("currency") if raw.get("currency") in ("EUR", "GBP") else None
    citations = [
        {"rule": str(c.get("rule", "")), "quote": str(c.get("quote", ""))}
        for c in raw.get("citations") or []
        if isinstance(c, Mapping)
    ]
    return {
        "route": f"{trip.origin}–{trip.destination}",
        "distance_km": round(float(raw.get("distance_km") or 0)),
        "regime": regime,
        "eligible": bool(raw.get("eligible")),
        "amount": int(raw.get("amount") or 0),
        "currency": currency,
        "reduced": bool(raw.get("reduced")),
        "reasons": [str(r) for r in raw.get("reasons") or []][:3],
        "citations": citations,
    }


def claim_prompt(trip: Trip) -> str:
    rules = "\n\n".join(
        f"[{r['id']}] {r['source']}, {r['article']} ({r['status']}):\n{r['text']}"
        for r in load_rules()
        if r["text"]
    )
    facts = json.dumps(trip.facts(), ensure_ascii=False)
    return f"""You are the claim engine of a flight compensation agent. Decide whether this passenger is owed fixed compensation under EU261 or UK261, and how much.

Your answer is checked before the passenger sees it: every quote must appear word for word in the rule text below, and the regulation, the distance and the amount are recomputed independently. A wrong answer is blocked, so be exact.

Trip facts (carrier: "eu" = an EU, EEA or Swiss airline, "uk" = a UK airline, "other" = any other airline):
{facts}

Use the tools: call lookup_airport for both airport codes to learn their countries, and great_circle_km for the distance. Never estimate the distance yourself.

Which regulation applies (from Article 3(1) of each):
- EU zone: {", ".join(sorted(EU))} (EEA countries and Switzerland are treated as EU). UK zone: GB.
- A flight departing from the EU zone is EU261; departing from the UK zone is UK261.
- Otherwise: arriving in the EU zone on an "eu" airline is EU261; arriving in the UK zone on an "eu" or "uk" airline is UK261; arriving in the EU zone on a "uk" airline is UK261. Anything else: no regulation applies.

How to decide:
- The amount comes from Article 7(1) of the regulation that applies; the EU's intra-Community rule does not exist in the UK version.
- A delay qualifies when the arrival delay is 180 minutes or more (Sturgeon for EU261, Article 6(3) for UK261). Never reduce the amount for a delay.
- A cancellation qualifies unless one of the exceptions in Article 5(1)(c) applies. Only for a cancellation with re-routing, Article 7(2) halves the amount when the replacement arrives within its limit (120, 180 or 240 minutes by distance band); then set "reduced": true.
- Denied boarding qualifies under Article 4(3).

Rules:
{rules}

Reply with only one JSON object:
{{"regime": "EU261" | "UK261" | null, "distance_km": <integer from great_circle_km>, "eligible": <bool>, "amount": <integer, 0 if not eligible>, "currency": "EUR" | "GBP" | null, "reduced": <bool>, "reasons": [<one or two short sentences for the passenger>], "citations": [{{"rule": "<rule id>", "quote": "<5 to 25 words copied exactly from that rule>"}}]}}
Cite the Article 7(1) point that sets the amount and the rule that makes the event qualify. If no regulation applies, use regime null, amount 0, currency null, and cite eu-art3-1."""


def letter_prompt(trip: Trip, claim: Mapping[str, Any]) -> str:
    money = f"{'€' if claim['currency'] == 'EUR' else '£'}{claim['amount']}"
    details = {
        "passenger": trip.passenger or "[your name]",
        "flight": trip.flight or "[flight number]",
        "date": trip.date or "[date]",
        "booking_reference": trip.booking or "[booking reference]",
        "route": f"{trip.origin} to {trip.destination}",
        "event": trip.event,
        "arrival_delay_minutes": trip.arrival_delay_minutes,
    }
    verified = {k: claim[k] for k in ("regime", "distance_km", "amount", "currency", "reduced")}
    return f"""Write a claim letter from this passenger to the airline's customer relations team.

Passenger and flight: {json.dumps(details, ensure_ascii=False)}
Verified claim (already checked; do not change any number): {json.dumps(verified)}

The letter must ask for exactly {money}, name Regulation (EC) No 261/2004 (say "as it applies in the United Kingdom" for UK261) and Article 7, give the flight, date and booking reference, ask for payment within 14 days, and ask the airline to explain any extraordinary circumstances with evidence. Plain text, polite and firm, under 170 words, signed with the passenger's name.

Reply with only one JSON object: {{"text": "<the letter>", "amount": {claim["amount"]}, "currency": "{claim["currency"]}"}}"""


def tamper_claim(claim: Json, bugs: frozenset[str]) -> Json:
    claim = {**claim, "citations": list(claim.get("citations", []))}
    if "overclaim" in bugs and claim.get("eligible") and claim.get("currency") in TOP:
        claim["amount"] = TOP[claim["currency"]]
    if "cite" in bugs and claim.get("regime"):
        prefix = "eu" if claim["regime"] == "EU261" else "uk"
        claim["citations"].append(
            {
                "rule": f"{prefix}-art7-1",
                "quote": "Passengers shall always receive the highest amount of compensation",
            }
        )
    return claim


def tamper_letter(letter: Json, bugs: frozenset[str]) -> Json:
    if "letter" not in bugs or letter.get("currency") not in TOP:
        return letter
    sign = "€" if letter["currency"] == "EUR" else "£"
    top = TOP[letter["currency"]]
    text = str(letter.get("text", "")).replace(f"{sign}{letter.get('amount')}", f"{sign}{top}")
    return {**letter, "amount": top, "text": text}


def browser_ask() -> Ask:
    from js import tystioAsk  # type: ignore[import-not-found]

    async def ask(prompt: str, tools: str) -> str:
        return str(await tystioAsk(prompt, tools))

    return ask


def make_runtime(
    bugs: Sequence[str],
    log: AuditLog,
    ask: Ask | None = None,
    seen: dict[str, Json] | None = None,
) -> Runtime:
    airports = load_airports()
    active = frozenset(b for b in bugs if b in BUGS)
    seen = {} if seen is None else seen

    async def claim_engine(request: Json) -> Json:
        trip = Trip.from_json(request)
        if ask is None:
            claim = {**propose(trip, airports), "engine": "rules"}
        else:
            reply = parse_json(await ask(claim_prompt(trip), "flight"))
            claim = {**normalize_claim(reply, trip), "engine": "claude"}
        seen["claim"] = tamper_claim(claim, active)
        return seen["claim"]

    async def letter_writer(request: Json) -> Json:
        trip, claim = Trip.from_json(request["trip"]), request["claim"]
        if ask is None:
            letter = write_letter(trip, claim)
        else:
            reply = parse_json(await ask(letter_prompt(trip, claim), "none"))
            letter = {
                "to": "airline",
                "text": str(reply.get("text", "")),
                "amount": int(reply.get("amount") or 0),
                "currency": reply.get("currency"),
            }
        seen["letter"] = tamper_letter(letter, active)
        return seen["letter"]

    return Runtime.development(
        models={CLAIM_MODEL: claim_engine, LETTER_MODEL: letter_writer},
        agents=list(AGENTS.values()),
        verifiers=[regulation_quote, recompute, letter_matches],
        audit=log,
    )


def _row(result: ReleaseResult, attempted: Json) -> Json:
    return {
        "value": attempted if result.value is None else result.value,
        "decision": result.decision.value,
        "reason": result.reason,
        "diagnostics": [{"code": d.code, "detail": d.detail} for d in result.diagnostics],
    }


def unknown_airport(trip: Mapping[str, Any]) -> str | None:
    airports = load_airports()
    for key in ("origin", "destination"):
        code = str(trip.get(key, "")).upper()
        if code not in airports:
            return f"Unknown airport code {code or '(empty)'}"
    return None


def viewer_app() -> AgentApp:
    return AgentApp(runtime=make_runtime((), AuditLog()), agents=list(AGENTS.values()))


def _ask_for(engine: str, ask: Ask | None) -> Ask | None:
    if engine != "claude":
        return None
    return ask if ask is not None else browser_ask()


async def run(
    trip_data: Mapping[str, Any],
    bugs: Sequence[str] = (),
    engine: str = "rules",
    ask: Ask | None = None,
) -> Json:
    problem = unknown_airport(trip_data)
    if problem:
        return {"error": problem}
    trip = dict(trip_data)
    log, seen = AuditLog(), dict[str, Json]()
    runtime = make_runtime(bugs, log, _ask_for(engine, ask), seen)
    rule_map = {r["id"]: r for r in load_rules()}
    out: Json = {"claim": None, "letter": None, "rules": {}, "log": log.events, "engine": engine}
    try:
        async with runtime.run("flight-claim") as ctx:
            released = await flight_claim(ctx, trip)
            attempted = seen["claim"]
            out["claim"] = _row(released, attempted)
            out["rules"] = {
                c["rule"]: rule_map[c["rule"]]
                for c in attempted["citations"]
                if c["rule"] in rule_map
            }
        verified = released.value
        if verified is not None and verified["eligible"]:
            async with runtime.run("flight-claim-letter") as ctx:
                sent = await claim_letter(ctx, trip, verified)
                out["letter"] = _row(sent, seen["letter"])
    except Exception as error:  # noqa: BLE001 -- any failure is shown on the page instead of the result
        out["error"] = f"{type(error).__name__}: {error}"
    finally:
        await runtime.aclose()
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
    trip = payload.get("trip")
    problem = None if isinstance(trip, Mapping) else "input needs a trip object"
    problem = problem or unknown_airport(trip if isinstance(trip, Mapping) else {})
    if target is None or problem:
        response["message"] = problem or f"Unknown agent {agent_id}"
        return {"response": response, "log": log.events}
    runtime = make_runtime(bugs, log, _ask_for(engine, ask))
    try:
        async with runtime.run(f"viewer-{agent_id}") as ctx:
            result: ReleaseResult = await target(ctx, **payload)
            response.update(
                run_id=ctx.run_id,
                status="ok",
                outcome=result.decision.value,
                reason=result.reason,
                output=result.value,
                diagnostics=[d.code for d in result.diagnostics],
            )
    except Exception as error:  # noqa: BLE001 -- any agent failure becomes the run panel's error message
        response["message"] = f"{type(error).__name__}: {error}"
    finally:
        await runtime.aclose()
    return {"response": response, "log": log.events}


SAMPLE: Json = {
    "origin": "DUB",
    "destination": "ATH",
    "carrier": "eu",
    "event": "delay",
    "arrival_delay_minutes": 220,
    "passenger": "Alex Morgan",
    "flight": "ZZ 2610",
    "date": "2026-11-14",
    "booking": "K7QX2P",
}
