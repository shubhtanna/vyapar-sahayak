"""Unit economics at 1,000 and 10,000 active businesses (case deliverable 5).

Every number below is an ASSUMPTION to be replaced by pilot data. Change them and re-run:
    python tools/unit_economics.py
"""
from __future__ import annotations

import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

SCENARIOS = {
    1_000: {
        # revenue (per active business per month unless stated)
        "plus_share": 0.08,             # share of actives on Plus at ₹99/month
        "loan_share_per_month": 0.01,   # share of actives who get a loan through a JECP lender partner each month
        "avg_loan": 50_000,             # ₹ disbursed per loan
        "lender_fee": 0.015,            # lender pays 1.5% of the amount disbursed
        "csr_onboarding_grant": 300,    # ₹ one-time per new active business (CSR/government programme)
        "new_actives_per_month": 100,
        # variable cost per active business per month
        "ai": 5,                        # OpenAI gpt-5-mini at ~30 entries + pitches/month (token maths in PHASE3_GUIDE)
        "voice": 8,                     # speech-to-text, ~half of users, ~15 min/month (price NOT verified)
        "sakhi_support": 30,            # one Sakhi (₹6,000/month) supports ~200 active shops
        "sakhi_onboarding": 100,        # ₹ one-time per shop still active at day 30
        # fixed per month
        "team": 150_000,                # part-time product/dev + ops lead
        "infra": 3_000,                 # server, database, backups
    },
    10_000: {
        "plus_share": 0.12, "loan_share_per_month": 0.02, "avg_loan": 50_000, "lender_fee": 0.015,
        "csr_onboarding_grant": 300, "new_actives_per_month": 700,
        "ai": 5, "voice": 8, "sakhi_support": 15, "sakhi_onboarding": 100,
        "team": 400_000, "infra": 15_000,
    },
}
PLUS_PRICE = 99


def run(n: int, a: dict) -> dict[str, float]:
    plus = n * a["plus_share"] * PLUS_PRICE
    lender = n * a["loan_share_per_month"] * a["avg_loan"] * a["lender_fee"]
    csr = a["new_actives_per_month"] * a["csr_onboarding_grant"]
    variable = n * (a["ai"] + a["voice"] + a["sakhi_support"])
    onboarding = a["new_actives_per_month"] * a["sakhi_onboarding"]
    fixed = a["team"] + a["infra"]
    revenue = plus + lender
    return {"plus": plus, "lender": lender, "revenue": revenue, "csr": csr, "variable": variable,
            "onboarding": onboarding, "fixed": fixed,
            "contribution": revenue - variable - onboarding,
            "net_before_csr": revenue - variable - onboarding - fixed,
            "net_after_csr": revenue + csr - variable - onboarding - fixed,
            "rev_per_active": revenue / n, "var_per_active": variable / n}


def lakh(x: float) -> str:
    return f"{x / 100_000:+.2f} L" if abs(x) >= 100_000 else f"₹{x:+,.0f}"


if __name__ == "__main__":
    rows = [("Plus subscriptions", "plus"), ("Lender referral fees", "lender"), ("= Earned revenue", "revenue"),
            ("Variable cost (AI, voice, Sakhi support)", "variable"), ("Sakhi onboarding (new shops)", "onboarding"),
            ("= Contribution", "contribution"), ("Fixed (team, infra)", "fixed"),
            ("= Net before CSR", "net_before_csr"), ("CSR / govt onboarding grants", "csr"),
            ("= Net after CSR", "net_after_csr")]
    res = {n: run(n, a) for n, a in SCENARIOS.items()}
    print(f"{'Monthly, ₹':45}" + "".join(f"{n:>14,} active" for n in res))
    for label, k in rows:
        sign = -1 if k in ("variable", "onboarding", "fixed") else 1
        print(f"{label:45}" + "".join(f"{lakh(sign * r[k]):>21}" for r in res.values()))
    for n, r in res.items():
        print(f"\n{n:,}: earned revenue ₹{r['rev_per_active']:.1f} vs variable cost ₹{r['var_per_active']:.1f} "
              f"per active business per month")
