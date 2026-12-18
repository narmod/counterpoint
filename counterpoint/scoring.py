"""Financial independence score (0-100).

The score says who pays for a newsroom, not whether its articles are true.
The more an outlet lives on its own readers, the higher the score; the more it
depends on a billionaire, an industrial group, the State or advertising, the lower.

Every point added or removed is returned as a reason with its evidence, so the
reader can check and challenge it.
"""
from __future__ import annotations

# Weight of one euro coming from each kind of funder (1 = fully independent money).
FUNDING_WEIGHTS = {
    "readers": 1.0,        # subscriptions, single-copy sales
    "donations": 0.95,     # small donations from readers
    "foundation": 0.6,     # non-profit foundation or endowment fund
    "advertising": 0.35,
    "state": 0.25,         # public broadcasting fee, State budget, press subsidies
    "owner": 0.1,          # losses covered by the owner
    "other": 0.5,
}

MODEL_BASE = {             # used when the revenue breakdown is not published
    "reader_funded": 85,
    "donation_funded": 85,
    "mixed": 55,
    "ad_funded": 40,
    "public_service": 35,
    "unknown": 50,
}

# Penalty for full ownership; scaled by the share each ultimate owner effectively holds.
OWNER_PENALTY = {"billionaire": -30, "company": -15, "state": -10, "cooperative": -8, "person": -5, "non_profit": 0}


def score_source(source: dict, owners: dict | None) -> dict:
    """source: catalogue entry (see data/sources.yaml); owners: result of Ownership.owners()."""
    funding = source.get("funding") or {}
    shares = {k: v for k, v in (funding.get("shares") or {}).items() if isinstance(v, (int, float))}
    reasons: list[dict] = []
    confidence = "low"

    total = sum(shares.values())
    if total > 0:
        base = 100 * sum(FUNDING_WEIGHTS.get(k, 0.5) * v for k, v in shares.items()) / total
        reasons.append({"key": "funding_breakdown", "value": round(base), "shares": shares,
                        "evidence": funding.get("evidence")})
        confidence = "high" if funding.get("evidence") else "medium"
    else:
        model = funding.get("model", "unknown")
        base = MODEL_BASE.get(model, 50)
        reasons.append({"key": f"model_{model}", "value": base, "evidence": funding.get("evidence")})
        if funding.get("evidence"):
            confidence = "medium"

    penalty = 0
    if owners and owners.get("ultimate"):
        by_kind: dict[str, float] = {}
        for o in owners["ultimate"]:
            share = o.get("share", 1.0)
            # a stake of 50 % or more is control: full penalty
            weight = 1.0 if share >= 0.5 else share * 2
            by_kind[o["kind"]] = min(1.0, by_kind.get(o["kind"], 0) + weight)
        for kind, weight in sorted(by_kind.items(), key=lambda kv: OWNER_PENALTY.get(kv[0], -5)):
            cut = round(OWNER_PENALTY.get(kind, -5) * weight)
            if cut:
                penalty += cut
                reasons.append({"key": "owner_" + kind, "value": cut,
                                "owners": [o["name"] for o in owners["ultimate"] if o["kind"] == kind],
                                "evidence": owners["credit"]["url"]})
        if confidence == "low":
            confidence = "medium"
    elif source.get("ownership", {}).get("independent"):
        penalty += 5
        reasons.append({"key": "owner_independent", "value": 5,
                        "evidence": source["ownership"].get("evidence")})

    aid = funding.get("press_aid_eur")
    if isinstance(aid, (int, float)) and aid > 0:
        cut = -min(10, round(aid / 1_000_000))
        if cut:
            penalty += cut
            reasons.append({"key": "press_aid", "value": cut, "amount": aid,
                            "evidence": funding.get("press_aid_evidence")})

    value = max(0, min(100, round(base + penalty)))
    return {"score": value, "confidence": confidence, "reasons": reasons}
