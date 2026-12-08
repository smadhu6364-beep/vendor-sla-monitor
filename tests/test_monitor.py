"""Tests: the monitor must find every problem planted in the simulated data,
and its building blocks must behave as documented."""
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import generate_data as gen  # noqa: E402
import monitor  # noqa: E402


@pytest.fixture(scope="module")
def result(tmp_path_factory):
    out = tmp_path_factory.mktemp("out")
    payload = monitor.main(ROOT / "data", out)
    return payload, pd.read_csv(out / "alerts.csv")


def weeks_flagged(alerts, vendor, issue):
    hits = alerts[(alerts.vendor == vendor) & (alerts.issue == issue)]
    weeks = set()
    for d in hits.detail:
        span = d.replace("weeks ", "").replace("week ", "")
        a, _, b = span.partition("-")
        weeks.update(range(int(a), int(b or a) + 1))
    return weeks


def test_quality_dip_caught(result):
    _, alerts = result
    planted = set(gen.PLANTED["quality_dip"]["weeks"])
    assert planted <= weeks_flagged(alerts, "Vendor C", "Quality drop")
    row = alerts[(alerts.vendor == "Vendor C") & (alerts.issue == "Quality drop")].iloc[0]
    assert row.caught_by == "SLA, p-chart, CUSUM"


def test_attendance_drop_caught(result):
    _, alerts = result
    planted = set(gen.PLANTED["attendance"]["weeks"])
    assert planted <= weeks_flagged(alerts, "Vendor F", "Attendance below 92%")


def test_backlog_caught(result):
    _, alerts = result
    # October 2026 = weeks 18-22 of the series
    assert {19, 20, 21} <= weeks_flagged(alerts, "Vendor E", "Output below 98% of target")


def test_only_the_planted_invoice_is_flagged(result):
    payload, _ = result
    flagged = [(r["vendor"], r["month"]) for r in payload["invoices"] if r["needs_review"]]
    assert flagged == [("Vendor B", "2026-09")]


def test_overbilling_amount_matches_variance(result):
    payload, _ = result
    r = next(r for r in payload["invoices"] if r["needs_review"])
    assert r["hours_variance"] == pytest.approx(0.07, abs=0.01)
    assert r["overbilled_eur"] == pytest.approx((r["hours_invoiced"] - r["hours_logged"]) * r["rate_eur"], abs=0.05)


def test_p_chart_limit_is_below_baseline():
    weekly = pd.DataFrame({"vendor": ["X"] * 10, "week": range(1, 11),
                           "qa_rate": [0.97] * 10, "qa_n": [400] * 10})
    out = monitor.add_p_chart(weekly)
    assert (out["lcl"] < out["p_bar"]).all()
    assert not out["qa_out_of_control"].any()


def test_incidents_group_consecutive_weeks():
    weekly = pd.DataFrame({"vendor": ["X"] * 6, "week": range(1, 7),
                           "quality_met": [True, False, False, True, False, True],
                           "qa_out_of_control": [False] * 6, "output_met": [True] * 6,
                           "attendance_met": [True] * 6})
    inc = monitor.incidents(weekly)
    q = inc[inc.issue == "Quality below 95% SLA"][["first_week", "last_week"]].values.tolist()
    assert q == [[2, 3], [5, 5]]


def test_single_week_output_dip_is_ignored():
    weekly = pd.DataFrame({"vendor": ["X"] * 4, "week": range(1, 5),
                           "quality_met": [True] * 4, "qa_out_of_control": [False] * 4,
                           "output_met": [True, False, True, True], "attendance_met": [True] * 4})
    assert monitor.incidents(weekly).empty


def test_cusum_catches_drift_and_ignores_one_off_dip(result):
    _, alerts = result
    q = alerts[alerts.issue == "Quality drop"]
    cusum = set(q[q.caught_by.str.contains("CUSUM")].vendor)
    assert {"Vendor C", "Vendor D"} <= cusum
    assert "Vendor A" not in cusum


def test_drift_caught_by_p_chart(result):
    _, alerts = result
    row = alerts[(alerts.vendor == "Vendor D") & (alerts.issue == "Quality drop")].iloc[0]
    assert "p-chart" in row.caught_by


def test_ranking_is_complete_and_shows_disputed_money(result):
    payload, _ = result
    rk = {r["vendor"]: r for r in payload["ranking"]}
    assert len(rk) == 6
    assert all(0 <= r["score"] <= 100 for r in rk.values())
    assert rk["Vendor B"]["disputed_eur"] == pytest.approx(5973.75, abs=0.5)
    assert all(r["cost_per_accepted_task_eur"] > 0 for r in rk.values())


def test_every_alert_has_a_euro_figure_and_is_sorted(result):
    _, alerts = result
    assert alerts["impact_eur"].notna().all()
    assert list(alerts["impact_eur"]) == sorted(alerts["impact_eur"], reverse=True)
    backlog = alerts[(alerts.vendor == "Vendor E") & alerts.issue.str.startswith("Output")]
    assert backlog["impact_eur"].iloc[0] > 0


def test_cusum_stops_after_vendor_recovers(result):
    _, alerts = result
    assert max(weeks_flagged(alerts, "Vendor C", "Quality drop")) <= 19


def test_one_quality_problem_is_one_alert(result):
    _, alerts = result
    q = alerts[alerts.issue == "Quality drop"]
    assert q.groupby("vendor").size().max() == 1
