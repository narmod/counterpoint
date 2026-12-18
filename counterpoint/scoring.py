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

# State Media Monitor class of a public or state outlet (statemediamonitor.com): editorial independence or control
STATE_MEDIA = {"SC": -25, "CaPu": -20, "CaPr": -15, "IP": 10, "ISF": 5, "ISFM": 5, "ISM": 5}

INDEPENDENT_BONUS = 5          # outlet owned by its staff or readers (no owner in the dataset)
PRESS_AID_POINTS_PER_MEUR = 1  # points removed per million euros of yearly press aid
PRESS_AID_MAX = 10


def default_params() -> dict:
    """The scale, as the admin page shows and edits it."""
    return {"funding_weights": dict(FUNDING_WEIGHTS), "model_base": dict(MODEL_BASE),
            "owner_penalty": dict(OWNER_PENALTY), "state_media": dict(STATE_MEDIA), "independent_bonus": INDEPENDENT_BONUS,
            "press_aid_points_per_meur": PRESS_AID_POINTS_PER_MEUR, "press_aid_max": PRESS_AID_MAX}


def merge_params(overrides: dict | None) -> dict:
    p = default_params()
    for k, v in (overrides or {}).items():
        if isinstance(p.get(k), dict) and isinstance(v, dict):
            p[k].update({kk: float(vv) for kk, vv in v.items() if kk in p[k] and isinstance(vv, (int, float))})
        elif k in p and isinstance(v, (int, float)):
            p[k] = v
    return p


def score_source(source: dict, owners: dict | None, params: dict | None = None) -> dict:
    """source: catalogue entry (see data/sources.yaml); owners: result of Ownership.owners()."""
    p = params or default_params()
    FUNDING_WEIGHTS, MODEL_BASE, OWNER_PENALTY = p["funding_weights"], p["model_base"], p["owner_penalty"]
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
    elif (source.get("ownership") or {}).get("independent") and p["independent_bonus"]:
        bonus = round(p["independent_bonus"])
        penalty += bonus
        reasons.append({"key": "owner_independent", "value": bonus,
                        "evidence": source["ownership"].get("evidence")})

    sm = source.get("state_media")
    if isinstance(sm, dict) and sm.get("class") in p.get("state_media", {}):
        v = round(p["state_media"][sm["class"]])
        if v:
            penalty += v
            reasons.append({"key": "smm_" + sm["class"], "value": v, "entity": sm.get("entity"),
                            "evidence": sm.get("url") or "https://statemediamonitor.com"})
            if confidence == "low":
                confidence = "medium"

    aid = funding.get("press_aid_eur")
    if isinstance(aid, (int, float)) and aid > 0:
        cut = -min(round(p["press_aid_max"]), round(aid / 1_000_000 * p["press_aid_points_per_meur"]))
        if cut:
            penalty += cut
            reasons.append({"key": "press_aid", "value": cut, "amount": aid,
                            "evidence": funding.get("press_aid_evidence")})

    value = max(0, min(100, round(base + penalty)))
    return {"score": value, "confidence": confidence, "reasons": reasons}
