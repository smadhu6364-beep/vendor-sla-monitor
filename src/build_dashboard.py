"""Build docs/index.html: a self-contained dashboard from output/dashboard.json.

The page embeds the data as JSON and draws charts with Chart.js (from cdnjs),
so it works on GitHub Pages with no server.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

TEMPLATE = r"""<!DOCTYPE html>
<html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>Vendor SLA Monitor</title>
<meta name="claude:search" content="A dashboard that monitors six outsourced data-labelling vendors over 26 weeks of simulated data. It shows alerts, a QA pass-rate control chart per vendor, a weekly output heatmap and an invoice reconciliation table. Similar to a vendor scorecard or SLA tracking report.">
<meta name="claude:viewport-fit-sides" content="cover">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;600&family=IBM+Plex+Mono:wght@500&display=swap">
<script src="https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.1/chart.umd.min.js"></script>
<style>
:root{--bg:#f6f7f9;--card:#fff;--fg:#1b2330;--muted:#5d6878;--line:#dde2ea;--accent:#2f5fd0;--bad:#c2410c;--ok:#15803d;--band:#e8eefc}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){--bg:#11151c;--card:#181e27;--fg:#e6eaf0;--muted:#97a2b3;--line:#2a3340;--accent:#7aa2ff;--bad:#fb923c;--ok:#4ade80;--band:#1e2a44;color-scheme:dark}}
:root[data-theme="dark"]{--bg:#11151c;--card:#181e27;--fg:#e6eaf0;--muted:#97a2b3;--line:#2a3340;--accent:#7aa2ff;--bad:#fb923c;--ok:#4ade80;--band:#1e2a44;color-scheme:dark}
body{background:var(--bg);color:var(--fg);font:15px/1.5 "IBM Plex Sans",system-ui,sans-serif}
.wrap{max-width:1100px;margin:0 auto;padding-block:28px 48px;padding-left:max(16px,env(safe-area-inset-left,0px));padding-right:max(16px,env(safe-area-inset-right,0px));display:grid;gap:20px}
h1{font-size:1.6rem;margin:0;text-wrap:balance}h2{font-size:1.05rem;margin:0 0 10px}
.sub{color:var(--muted);margin:4px 0 0;max-width:70ch}
.tag{display:inline-block;font:500 .72rem "IBM Plex Mono",monospace;letter-spacing:.06em;text-transform:uppercase;background:var(--band);color:var(--accent);padding:2px 8px;border-radius:4px}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px;min-width:0}
.k{font:500 1.7rem "IBM Plex Mono",monospace}.kl{color:var(--muted);font-size:.85rem}
.scroll{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:.9rem}
th,td{text-align:left;padding:7px 10px;border-bottom:1px solid var(--line);white-space:nowrap}th{color:var(--muted);font-weight:600}
.bad{color:var(--bad);font-weight:600}.ok{color:var(--ok)}
select{font:inherit;padding:4px 8px;border-radius:6px;border:1px solid var(--line);background:var(--card);color:var(--fg)}
.row{display:flex;gap:12px;align-items:center;flex-wrap:wrap;justify-content:space-between}
.hm td{text-align:center;font:500 .78rem "IBM Plex Mono",monospace;padding:5px 4px}
footer{color:var(--muted);font-size:.85rem}
</style>
<div class="wrap">
 <header><span class="tag">Simulated data · Jun–Nov 2026</span>
  <h1>Vendor SLA Monitor</h1>
  <p class="sub">Six outsourced data-labelling vendors, 26 weeks. DuckDB SQL scores each vendor weekly, a p-chart and a CUSUM catch sudden and slow quality drops, invoices are reconciled against our own hours log, and every incident gets a euro cost.</p></header>
 <section class="kpis" id="kpis"></section>
 <section class="card"><h2>Incidents, costliest first</h2><p class="sub" style="margin:0 0 8px">One row per problem. "Caught by" shows which checks fired; the euro figure is counted once.</p><div class="scroll"><table id="alerts"></table></div></section>
 <section class="card"><h2>Vendor ranking</h2><p class="sub" style="margin:0 0 8px">Score = share of weeks each SLA was met (quality 40, output 30, billing 20, attendance 10). Note the top-ranked vendor also has the disputed invoice: a score alone can hide it.</p><div class="scroll"><table id="rank"></table></div></section>
 <section class="card"><div class="row"><h2>QA pass rate vs control limit</h2><select id="v"></select></div>
  <p class="sub" style="margin:0 0 8px">Red points fall below the lower control limit (3σ under the vendor's own baseline, weeks 1–8) or the 95% SLA. Try Vendor D: a slow drift from week 12.</p>
  <div style="position:relative;height:300px"><canvas id="qa"></canvas></div></section>
 <section class="card"><h2>Output vs target, by week</h2><p class="sub" style="margin:0 0 8px">Weekly tasks done as % of target. Below 98% is shaded.</p><div class="scroll"><table class="hm" id="hm"></table></div></section>
 <section class="card"><h2>Invoice reconciliation</h2><div class="scroll"><table id="inv"></table></div></section>
 <footer>Built by Madhu Sudhan Srinivas · Python, DuckDB SQL, pytest · Data is simulated with planted issues; the monitor finds them without being told where they are.</footer>
</div>
<script>
const D=__DATA__;
const css=n=>getComputedStyle(document.documentElement).getPropertyValue(n).trim();
const pct=x=>(x*100).toFixed(1)+'%';
const vendors=[...new Set(D.weekly.map(r=>r.vendor))];
const over=D.invoices.filter(r=>r.needs_review).reduce((s,r)=>s+r.overbilled_eur,0);
const eur=x=>'€'+Math.round(x).toLocaleString('en-IE');
const risk=D.alerts.reduce((s,a)=>s+a.impact_eur,0);
const kp=[[vendors.length,'vendors, 26 weeks'],[D.alerts.length,'incidents found'],[eur(risk),'estimated cost of incidents'],[eur(over),'over-billing caught before payment']];
document.getElementById('kpis').innerHTML=kp.map(([k,l])=>`<div class="card"><div class="k">${k}</div><div class="kl">${l}</div></div>`).join('');
document.getElementById('alerts').innerHTML='<tr><th>Vendor</th><th>Issue</th><th>When</th><th>Caught by</th><th style="text-align:right">Cost</th></tr>'+D.alerts.map(a=>`<tr><td>${a.vendor}</td><td>${a.issue}</td><td>${a.detail}</td><td>${a.caught_by}</td><td style="text-align:right" class="${a.impact_eur>0?'bad':''}">${a.impact_eur>0?eur(a.impact_eur):'–'}</td></tr>`).join('');
document.getElementById('rank').innerHTML='<tr><th>#</th><th>Vendor</th><th style="text-align:right">Score</th><th style="text-align:right">Quality</th><th style="text-align:right">Output</th><th style="text-align:right">Billing</th><th style="text-align:right">Attendance</th><th style="text-align:right">€ per accepted task</th><th style="text-align:right">Disputed</th></tr>'+D.ranking.map(r=>`<tr><td>${r.rank}</td><td>${r.vendor}</td><td style="text-align:right">${r.score.toFixed(1)}</td>${['quality_share','output_share','billing_share','attendance_share'].map(k=>`<td style="text-align:right">${Math.round(r[k]*100)}%</td>`).join('')}<td style="text-align:right">€${r.cost_per_accepted_task_eur.toFixed(2)}</td><td style="text-align:right" class="${r.disputed_eur>0?'bad':''}">${r.disputed_eur>0?eur(r.disputed_eur):'–'}</td></tr>`).join('');
const sel=document.getElementById('v');sel.innerHTML=vendors.map(v=>`<option>${v}</option>`).join('');sel.value='Vendor C';
let chart;
function draw(){const g=D.weekly.filter(r=>r.vendor===sel.value);if(chart)chart.destroy();
 const bad=g.map(r=>r.qa_out_of_control||!r.quality_met);
 chart=new Chart(document.getElementById('qa'),{type:'line',data:{labels:g.map(r=>'W'+r.week),datasets:[
  {label:'QA pass rate',data:g.map(r=>r.qa_rate*100),borderColor:css('--accent'),pointBackgroundColor:bad.map(b=>b?css('--bad'):css('--accent')),pointRadius:bad.map(b=>b?6:3),tension:.2},
  {label:'Lower control limit',data:g.map(r=>r.lcl*100),borderColor:css('--muted'),borderDash:[5,4],pointRadius:0},
  {label:'SLA 95%',data:g.map(()=>95),borderColor:css('--bad'),borderDash:[2,3],pointRadius:0}]},
 options:{maintainAspectRatio:false,scales:{y:{ticks:{callback:v=>v+'%',color:css('--muted')},grid:{color:css('--line')}},x:{ticks:{color:css('--muted')},grid:{display:false}}},plugins:{legend:{labels:{color:css('--fg')}}}}});}
sel.onchange=draw;draw();
const weeks=[...new Set(D.weekly.map(r=>r.week))];
document.getElementById('hm').innerHTML='<tr><th></th>'+weeks.map(w=>`<th>${w}</th>`).join('')+'</tr>'+vendors.map(v=>'<tr><th>'+v+'</th>'+weeks.map(w=>{const r=D.weekly.find(x=>x.vendor===v&&x.week===w);const low=r.output_rate<.98;return `<td style="${low?'background:var(--band);color:var(--bad)':''}">${Math.round(r.output_rate*100)}</td>`}).join('')+'</tr>').join('');
document.getElementById('inv').innerHTML='<tr><th>Vendor</th><th>Month</th><th>Hours logged</th><th>Hours invoiced</th><th>Variance</th><th>Status</th></tr>'+D.invoices.map(r=>`<tr><td>${r.vendor}</td><td>${r.month}</td><td>${r.hours_logged.toFixed(1)}</td><td>${r.hours_invoiced.toFixed(1)}</td><td class="${r.needs_review?'bad':''}">${(r.hours_variance*100).toFixed(1)}%</td><td class="${r.needs_review?'bad':'ok'}">${r.needs_review?'Review: €'+r.overbilled_eur.toLocaleString('en-IE'):'OK'}</td></tr>`).join('');
</script>
"""


def main() -> None:
    data = json.loads((ROOT / "output" / "dashboard.json").read_text())
    docs = ROOT / "docs"
    docs.mkdir(exist_ok=True)
    (docs / "index.html").write_text(TEMPLATE.replace("__DATA__", json.dumps(data)), encoding="utf-8")
    print("wrote", docs / "index.html")


if __name__ == "__main__":
    main()
