# Vendor SLA Monitor

A small, tested pipeline that monitors outsourced (BPO) data-labelling vendors the way a partner-operations team would: a weekly SLA scorecard, a statistical check on quality, and invoice reconciliation before payment.

**Data is simulated.** Real vendor data is confidential, so `src/generate_data.py` builds 26 weeks of realistic operations data for 6 vendors (1,560 daily rows, 36 monthly invoices) and plants four problems in it. The monitor is not told where they are; the tests check that it finds all four.

## What it finds

| Planted problem | How the monitor catches it | Result |
|---|---|---|
| Vendor C quality drops ~6 points (weeks 14-17) | QA pass rate below 95% SLA **and** below the vendor's p-chart control limit | Caught, all 4 weeks |
| Vendor E falls 12% short on output (Oct 2026) | Output below 98% of target for 2+ weeks in a row | Caught, weeks 18-22 |
| Vendor F staff no-shows (weeks 20-23) | Attendance below 92% (and the output dip that follows) | Caught, all 4 weeks |
| Vendor B bills 7% more hours than logged (Sep 2026) | Invoice hours vs our own hours log, >2% variance | Caught: +7.0%, EUR 5,973.75 |

It also flagged one thing nobody planted: Vendor A's QA fell to 94.3% in week 16, below its control limit. In real work that is worth a question to the vendor, so the flag stays.

## How it works

1. **SQL (DuckDB)**, `sql/weekly_sla.sql`: weekly QA pass rate, output vs target and attendance per vendor, each checked against its SLA.
2. **SQL**, `sql/invoice_reconciliation.sql`: joins each monthly invoice to the hours in our ops log and flags variances above 2%, with the euro amount at stake.
3. **p-chart** (`src/monitor.py`): each vendor's own baseline pass rate (weeks 1-8) sets a lower control limit, `p̄ − 3·√(p̄(1−p̄)/n)`, so a drop that is unusual *for that vendor* is flagged even before it breaks the flat 95% SLA.
4. **Noise control**: output is noisy week to week, so an output alert needs 2+ consecutive weeks. This cut alerts from 16 to 9 without missing a planted issue.
5. **Dashboard** (`src/build_dashboard.py`): a self-contained HTML page in `docs/` with the alerts, a QA control chart per vendor, an output heatmap and the invoice table.

## Run it

```bash
pip install -r requirements.txt
python src/generate_data.py      # writes data/
python src/monitor.py            # prints alerts, writes output/
python src/build_dashboard.py    # writes docs/index.html
python -m pytest -q              # 8 tests
```

## What I learned

- My first generator made every vendor miss output, because it cut output whenever anyone was absent. Real vendors staff for normal absence. Checking the results against common sense caught it.
- A flat SLA threshold and a statistical control limit answer different questions: "is it bad?" and "is it unusual for this vendor?". Using both gives earlier warnings with fewer false alarms.

Built by Madhu Sudhan Srinivas (MSc Business Analytics, DCU).
