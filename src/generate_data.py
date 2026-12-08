"""Generate a SIMULATED dataset of outsourced (BPO) data-labelling vendors.

Why simulated: real vendor SLA data is confidential, so this script builds a
realistic stand-in with known problems planted in it. The monitor's job is to
find those problems on its own. Every planted issue is listed in PLANTED so the
tests can check the monitor catches all of them.

Output (data/):
  daily_ops.csv  one row per vendor x workstream x day (operations log)
  invoices.csv   one row per vendor x month (what the vendor billed us)
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from pathlib import Path

SEED = 42
START, DAYS = "2026-06-01", 182          # 26 weeks, Jun-Nov 2026
DATA_DIR = Path(__file__).resolve().parents[1] / "data"

# vendor -> (base QA pass rate, hourly rate EUR, planned headcount per workstream)
VENDORS = {
    "Vendor A": (0.975, 14.0, 20),
    "Vendor B": (0.970, 13.5, 25),
    "Vendor C": (0.972, 12.0, 30),
    "Vendor D": (0.980, 16.0, 15),
    "Vendor E": (0.968, 12.5, 22),
    "Vendor F": (0.974, 13.0, 18),
}
WORKSTREAMS = {"Annotation": 1.0, "Model evaluation": 0.6}   # relative task volume

# The problems hidden in the data (the "answer key").
PLANTED = {
    "quality_dip":   {"vendor": "Vendor C", "weeks": range(14, 18)},  # QA falls ~6 pts
    "backlog":       {"vendor": "Vendor E", "month": "2026-10"},      # output 12% short
    "attendance":    {"vendor": "Vendor F", "weeks": range(20, 24)},  # staff no-shows
    "over_invoice":  {"vendor": "Vendor B", "month": "2026-09"},      # bills 7% extra hours
    # Slow decline: QA slips 0.35 pts a week from week 12. Too gradual for a
    # single-week check to notice early; this is what CUSUM is for.
    "drift":         {"vendor": "Vendor D", "from_week": 12, "per_week": 0.0035},
}


def build_daily(rng: np.random.Generator) -> pd.DataFrame:
    dates = pd.date_range(START, periods=DAYS, freq="D")
    rows = []
    for vendor, (qa_base, _rate, hc) in VENDORS.items():
        for ws, vol in WORKSTREAMS.items():
            for d in dates:
                week = (d - dates[0]).days // 7 + 1
                weekend = d.day_of_week >= 5
                hc_planned = 0 if weekend else int(hc * vol)
                if hc_planned == 0:
                    continue                      # vendors work Mon-Fri only
                attend = rng.normal(0.96, 0.015)
                if vendor == PLANTED["attendance"]["vendor"] and week in PLANTED["attendance"]["weeks"]:
                    attend -= 0.10
                hc_present = int(round(hc_planned * min(attend, 1.0)))
                hours = round(hc_present * rng.normal(7.6, 0.2), 1)

                target = hc_planned * 60          # 60 tasks per planned person per day
                # Vendors staff for ~4% normal absence, so only absence beyond that hurts output.
                output_ratio = rng.normal(1.0, 0.03) * min((hc_present / hc_planned) / 0.96, 1.05)
                if vendor == PLANTED["backlog"]["vendor"] and d.strftime("%Y-%m") == PLANTED["backlog"]["month"]:
                    output_ratio *= 0.88
                done = int(target * output_ratio)

                qa = qa_base + rng.normal(0, 0.006)
                if vendor == PLANTED["quality_dip"]["vendor"] and week in PLANTED["quality_dip"]["weeks"]:
                    qa -= 0.06
                dr = PLANTED["drift"]
                if vendor == dr["vendor"] and week >= dr["from_week"]:
                    qa -= dr["per_week"] * (week - dr["from_week"] + 1)
                sampled = max(int(done * 0.05), 1)  # QA team re-checks 5% of tasks
                passed = int(rng.binomial(sampled, min(max(qa, 0), 1)))

                rows.append(dict(date=d.date(), week=week, vendor=vendor, workstream=ws,
                                 hc_planned=hc_planned, hc_present=hc_present,
                                 hours_logged=hours, tasks_target=target, tasks_done=done,
                                 qa_sampled=sampled, qa_passed=passed))
    return pd.DataFrame(rows)


def build_invoices(daily: pd.DataFrame, rng: np.random.Generator) -> pd.DataFrame:
    m = (daily.assign(month=pd.to_datetime(daily["date"]).dt.strftime("%Y-%m"))
              .groupby(["vendor", "month"], as_index=False)["hours_logged"].sum())
    inv = []
    for r in m.itertuples():
        rate = VENDORS[r.vendor][1]
        billed = r.hours_logged * rng.normal(1.0, 0.004)          # honest rounding noise
        if r.vendor == PLANTED["over_invoice"]["vendor"] and r.month == PLANTED["over_invoice"]["month"]:
            billed *= 1.07
        inv.append(dict(vendor=r.vendor, month=r.month, hours_invoiced=round(billed, 1),
                        rate_eur=rate, amount_eur=round(billed * rate, 2)))
    return pd.DataFrame(inv)


def main() -> None:
    rng = np.random.default_rng(SEED)
    DATA_DIR.mkdir(exist_ok=True)
    daily = build_daily(rng)
    invoices = build_invoices(daily, rng)
    daily.to_csv(DATA_DIR / "daily_ops.csv", index=False)
    invoices.to_csv(DATA_DIR / "invoices.csv", index=False)
    print(f"daily_ops: {len(daily):,} rows | invoices: {len(invoices)} rows")


if __name__ == "__main__":
    main()
