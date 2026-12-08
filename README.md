# Vendor SLA Monitor

A tested pipeline that monitors outsourced (BPO) data-labelling vendors the way a partner-operations team would. It produces a weekly SLA scorecard, runs two statistical checks on quality, reconciles invoices before payment, puts a euro cost on every incident and ranks the vendors.

**The data is simulated.** Real vendor data is confidential, so `src/generate_data.py` builds 26 weeks of realistic operations data: 6 vendors, 1,560 daily rows and 36 monthly invoices. It plants five problems in that data. The monitor is not told where they are, and 14 tests check that it finds all five.

## What it finds (costliest first)

| Vendor | Problem | Caught by | Est. cost |
|---|---|---|---|
| E | Output 12% short, weeks 18-22 (planted) | Output below 98% of target for 2+ weeks | €9,072 |
| B | Billed 7% more hours than our log, Sep (planted) | Invoice vs hours-log reconciliation | €5,974 |
| C | Quality drop, weeks 14-18 (planted) | SLA, p-chart, CUSUM | €5,530 |
| F | Staff no-shows, weeks 20-23 (planted) | Attendance below 92%, plus the output dip that follows | €5,023 |
| D | Slow quality drift from week 12 (planted) | CUSUM and p-chart, flagged from week 19 | €4,265 |
| C | Short output, weeks 5-6 | Output rule | €913 |
| A | One-week QA dip, week 16 (not planted) | SLA, p-chart (CUSUM ignores it) | €566 |

**How the cost is estimated:** for quality incidents, tasks done × (the vendor's normal pass rate − the actual pass rate); for output incidents, the target minus the tasks done. Both are then multiplied by the vendor's cost per accepted task. When several checks flag the same weeks, they are merged into one incident, so the money is counted once.

**Vendor ranking:** each vendor scores 0-100 on the share of weeks in which it met each SLA, weighted quality 40, output 30, billing 20 and attendance 10. Vendor B ranks first (95.5) even though it sent the over-billed invoice. A single score can hide the problem that matters most, so the ranking also shows the disputed euros and the cost per accepted task.

## How it works

1. **SQL (DuckDB):** `sql/weekly_sla.sql` calculates, for each vendor and week, the QA pass rate, output against target and attendance, and checks each against its SLA.
2. **SQL:** `sql/invoice_reconciliation.sql` joins each invoice to our own hours log and flags any difference over 2%, with the euro amount at stake.
3. **p-chart:** each vendor's own baseline (weeks 1-8) sets a lower control limit, `p̄ − 3·√(p̄(1−p̄)/n)`. This catches a drop that is unusual *for that vendor* before it breaks the flat 95% SLA.
4. **CUSUM** (lower, one-sided, k = 0.25σ, h = 5σ, restarts after recovery): adds up small shortfalls week by week, so it catches slow drift. In this data it flags Vendor D in the same week as the p-chart. Its real value here is that it ignores Vendor A's one-off dip, which means fewer false alarms.
5. **Noise control:** output is noisy from week to week, so an output alert needs 2 or more consecutive weeks.
6. **Ranking:** `sql/vendor_ranking.sql`.
7. **Dashboard:** `src/build_dashboard.py` builds a self-contained page in `docs/` with the costed incidents, the ranking, a QA control chart for each vendor, an output heatmap and the invoices.
8. **CI:** GitHub Actions regenerates the data and runs the tests on every push.

## Run it

```bash
pip install -r requirements.txt
python src/generate_data.py      # writes data/
python src/monitor.py            # prints alerts, writes output/
python src/build_dashboard.py    # writes docs/index.html
python -m pytest -q              # 14 tests
```

## What I learned

- My first data generator made every vendor miss its output target, because it cut output whenever anyone was absent. Real vendors staff for normal absence. Checking the results against common sense caught the bug.
- A flat SLA threshold and a control limit answer different questions: "Is it bad?" and "Is it unusual for this vendor?"
- I expected CUSUM to catch the slow drift earlier than the p-chart did. It didn't, so I report what it actually does: it cuts false alarms.
- Alerts are more useful in euros. Sorting by cost puts the backlog first, not the quality dip that looks most dramatic.

Built by Madhu Sudhan Srinivas (MSc Business Analytics, DCU).
