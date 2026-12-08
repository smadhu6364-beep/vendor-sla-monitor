"""Vendor SLA monitor.

1. Loads the ops log and invoices into DuckDB (in memory).
2. Runs the SQL scorecard and invoice reconciliation in sql/.
3. Adds a p-chart (statistical process control) on each vendor's weekly QA
   pass rate: a week is "out of control" if it falls below
   p_bar - 3 * sqrt(p_bar * (1 - p_bar) / n), where p_bar is the vendor's own
   pass rate in a baseline period (weeks 1-8) and n is that week's QA sample.
   This catches quality drops that are unusual FOR THAT VENDOR, even before
   they break the flat 95% SLA.
4. Groups breaches into incidents and writes output/alerts.csv and
   output/dashboard.json (the data behind the dashboard).
"""
from __future__ import annotations

import json
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
BASELINE_WEEKS = range(1, 9)
# Output is noisy week to week, so only alert when it misses 2+ weeks in a row.
MIN_WEEKS = {"Output below 98% of target": 2}


def load(con: duckdb.DuckDBPyConnection, data_dir: Path) -> None:
    con.execute(f"CREATE OR REPLACE VIEW daily_ops AS SELECT * FROM read_csv_auto('{(data_dir / 'daily_ops.csv').as_posix()}')")
    con.execute(f"CREATE OR REPLACE VIEW invoices AS SELECT * FROM read_csv_auto('{(data_dir / 'invoices.csv').as_posix()}')")


def run_sql(con: duckdb.DuckDBPyConnection, name: str) -> pd.DataFrame:
    return con.execute((ROOT / "sql" / name).read_text()).df()


def add_p_chart(weekly: pd.DataFrame) -> pd.DataFrame:
    out = []
    for vendor, g in weekly.groupby("vendor"):
        base = g[g["week"].isin(BASELINE_WEEKS)]
        p_bar = (base["qa_rate"] * base["qa_n"]).sum() / base["qa_n"].sum()
        g = g.copy()
        g["p_bar"] = p_bar
        g["lcl"] = p_bar - 3 * np.sqrt(p_bar * (1 - p_bar) / g["qa_n"])
        g["qa_out_of_control"] = g["qa_rate"] < g["lcl"]
        out.append(g)
    return pd.concat(out, ignore_index=True)


def add_cusum(weekly: pd.DataFrame, k: float = 0.25, h: float = 5.0) -> pd.DataFrame:
    """Lower one-sided CUSUM on each vendor's standardised weekly QA rate.

    z = (qa_rate - p_bar) / sqrt(p_bar(1 - p_bar) / n). The running sum
    S = min(0, S + z + k) only moves down when weeks keep coming in below
    baseline, so many small drops add up. Alarm when S < -h.
    k=0.25 targets small shifts (k is half the shift to detect, in sigmas);
    h=5 means one bad week alone cannot trigger it. On this data it catches
    Vendor C and Vendor D but ignores Vendor A's one-off week-16 dip, which
    the p-chart flags: fewer false alarms, not earlier ones (week 19 for D,
    same as the p-chart, because a strong week 13 resets the sum).
    """
    out = []
    for _, g in weekly.groupby("vendor"):
        g = g.sort_values("week").copy()
        z = (g["qa_rate"] - g["p_bar"]) / np.sqrt(g["p_bar"] * (1 - g["p_bar"]) / g["qa_n"])
        s, path = 0.0, []
        alarms = []
        for zi in z:
            s = min(0.0, s + zi + k)
            path.append(s)
            alarms.append(s < -h)
            if s < -h and zi >= 0:   # signal given and the vendor is back on baseline:
                s = 0.0              # restart, so a recovered vendor is not flagged for weeks
        g["cusum"] = path
        g["cusum_alarm"] = alarms
        out.append(g)
    return pd.concat(out, ignore_index=True)


def incidents(weekly: pd.DataFrame) -> pd.DataFrame:
    """Turn week-level breaches into incidents (runs of consecutive weeks)."""
    checks = {
        "Quality below 95% SLA": ~weekly["quality_met"],
        "Quality out of control (p-chart)": weekly["qa_out_of_control"],
        "Quality drifting down (CUSUM)": weekly.get("cusum_alarm", pd.Series(False, index=weekly.index)),
        "Output below 98% of target": ~weekly["output_met"],
        "Attendance below 92%": ~weekly["attendance_met"],
    }
    rows = []
    for issue, mask in checks.items():
        hit = weekly[mask][["vendor", "week"]]
        for vendor, g in hit.groupby("vendor"):
            weeks = sorted(g["week"])
            start = prev = weeks[0]
            for w in weeks[1:] + [None]:
                if w is not None and w == prev + 1:
                    prev = w
                    continue
                rows.append(dict(vendor=vendor, issue=issue, first_week=start, last_week=prev,
                                 weeks=prev - start + 1))
                if w is not None:
                    start = prev = w
    df = pd.DataFrame(rows, columns=["vendor", "issue", "first_week", "last_week", "weeks"])
    keep = df.apply(lambda r: r["weeks"] >= MIN_WEEKS.get(r["issue"], 1), axis=1)
    return df[keep].reset_index(drop=True)


def add_impact(inc: pd.DataFrame, weekly: pd.DataFrame, ranking: pd.DataFrame) -> pd.DataFrame:
    """Put a euro figure on each incident, using the vendor's cost per accepted task.

    Quality: extra failed tasks vs the vendor's baseline rate, which must be redone.
    Output:  tasks short of target in the incident weeks (work not delivered).
    Attendance has no separate figure: its cost shows up as the output shortfall.
    """
    cpt = ranking.set_index("vendor")["cost_per_accepted_task_eur"]
    vals = []
    for r in inc.itertuples():
        g = weekly[(weekly.vendor == r.vendor) & weekly.week.between(r.first_week, r.last_week)]
        if r.issue.startswith("Quality"):
            n = (g["tasks_done"] * (g["p_bar"] - g["qa_rate"]).clip(lower=0)).sum()
        elif r.issue.startswith("Output"):
            n = (g["tasks_target"] - g["tasks_done"]).clip(lower=0).sum()
        else:
            n = 0
        vals.append(round(float(n * cpt[r.vendor]), 0))
    return inc.assign(impact_eur=vals)


DETECTOR = {"Quality below 95% SLA": "SLA", "Quality out of control (p-chart)": "p-chart",
            "Quality drifting down (CUSUM)": "CUSUM"}


def merge_quality(inc: pd.DataFrame) -> pd.DataFrame:
    """One quality problem can trip the SLA check, the p-chart and CUSUM at once.
    Merge overlapping quality incidents per vendor into a single row that lists
    which detectors caught it, so its cost is counted once (the largest estimate)."""
    q = inc[inc.issue.isin(DETECTOR)].sort_values(["vendor", "first_week"])
    rest = inc[~inc.issue.isin(DETECTOR)].assign(caught_by=lambda d: d.issue.map(
        lambda i: "SLA" if "below" in i else "rule"))
    merged = []
    for vendor, g in q.groupby("vendor"):
        cur = None
        for r in g.itertuples():
            if cur and r.first_week <= cur["last_week"] + 1:
                cur["last_week"] = max(cur["last_week"], r.last_week)
                cur["impact_eur"] = max(cur["impact_eur"], r.impact_eur)
                cur["by"].add(DETECTOR[r.issue])
            else:
                if cur:
                    merged.append(cur)
                cur = dict(vendor=vendor, first_week=r.first_week, last_week=r.last_week,
                           impact_eur=r.impact_eur, by={DETECTOR[r.issue]})
        merged.append(cur)
    order = ["SLA", "p-chart", "CUSUM"]
    mq = pd.DataFrame([dict(vendor=m["vendor"], issue="Quality drop", first_week=m["first_week"],
                            last_week=m["last_week"], weeks=m["last_week"] - m["first_week"] + 1,
                            impact_eur=m["impact_eur"],
                            caught_by=", ".join(d for d in order if d in m["by"])) for m in merged])
    return pd.concat([mq, rest], ignore_index=True)


def main(data_dir: Path = ROOT / "data", out_dir: Path = ROOT / "output") -> dict:
    con = duckdb.connect()
    load(con, data_dir)
    weekly = add_cusum(add_p_chart(run_sql(con, "weekly_sla.sql")))
    recon = run_sql(con, "invoice_reconciliation.sql")
    inc = incidents(weekly)
    con.register("weekly", weekly)
    con.register("recon", recon)
    ranking = run_sql(con, "vendor_ranking.sql")
    inc = merge_quality(add_impact(inc, weekly, ranking))

    inv_flags = recon[recon["needs_review"]]
    alerts = pd.concat([
        inc.assign(detail=lambda d: d.apply(lambda r: f"week {r.first_week}" if r.first_week == r.last_week
                                              else f"weeks {r.first_week}-{r.last_week}", axis=1)),
        pd.DataFrame(dict(vendor=inv_flags["vendor"], issue="Invoice hours above log (>2%)", caught_by="reconciliation",
                          detail=inv_flags["month"] + ": +" + (inv_flags["hours_variance"] * 100).round(1).astype(str)
                          + "%", impact_eur=inv_flags["overbilled_eur"].round(0))),
    ], ignore_index=True)[["vendor", "issue", "detail", "caught_by", "impact_eur"]].sort_values("impact_eur", ascending=False, ignore_index=True)

    out_dir.mkdir(exist_ok=True)
    alerts.to_csv(out_dir / "alerts.csv", index=False)
    payload = {
        "weekly": weekly.round(4).to_dict(orient="records"),
        "invoices": recon.round(4).to_dict(orient="records"),
        "alerts": alerts.to_dict(orient="records"),
        "ranking": ranking.to_dict(orient="records"),
    }
    (out_dir / "dashboard.json").write_text(json.dumps(payload, default=str, indent=1))
    print(alerts.to_string(index=False))
    print()
    print(ranking[["rank", "vendor", "score", "cost_per_accepted_task_eur", "disputed_eur"]].to_string(index=False))
    return payload


if __name__ == "__main__":
    main()
