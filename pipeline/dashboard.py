"""Render the results as one self-contained HTML page (inline SVG, no external files)."""
from html import escape as e

CSS = """
:root{--bg:#fafaf7;--ink:#1d2433;--mut:#5d6677;--card:#fff;--line:#e3e1d8;--a:#2a6f97;--b:#c8553d;--ok:#3a7d44;--warn:#b7791f}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 system-ui,sans-serif}
main{max-width:980px;margin:0 auto;padding:28px 20px 60px}h1{font-size:28px;margin:0 0 4px}h2{font-size:20px;margin:36px 0 6px}
.sub{color:var(--mut);margin:0 0 20px}.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px}.card b{font-size:26px;display:block}
.card span{color:var(--mut);font-size:14px}.panel{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px;margin-top:10px}
.note{border-left:4px solid var(--warn);background:#fff8e8;padding:10px 14px;border-radius:6px;margin:10px 0;font-size:15px}
.note.good{border-color:var(--ok);background:#eef7ef}table{border-collapse:collapse;width:100%;font-size:15px}
th,td{padding:7px 8px;border-bottom:1px solid var(--line);text-align:left}th{color:var(--mut);font-weight:600}td.n,th.n{text-align:right}
.small{color:var(--warn)}svg text{font:13px system-ui,sans-serif;fill:var(--ink)}.mut{color:var(--mut)}footer{margin-top:40px;color:var(--mut);font-size:14px}
@media(prefers-color-scheme:dark){:root{--bg:#14171f;--ink:#e8e9ee;--mut:#9aa3b5;--card:#1c212c;--line:#2d3444;--a:#6db3e0;--b:#f08a72}.note{background:#2b2515}.note.good{background:#17261a}}
"""

from urllib.parse import quote
from fetch import COND

def source_line(src):
    """Where the data came from, with links to the original dataset and the exact search."""
    search = "https://clinicaltrials.gov/search?cond=" + quote(COND)
    snap = (src.get("data_timestamp") or src.get("fetched_on") or "unknown")[:10]
    return (f'Source: <a href="https://clinicaltrials.gov">ClinicalTrials.gov</a> (<a href="{search}">view this exact search</a>), '
            f'data as of {e(snap)}. Courtesy of the U.S. National Library of Medicine.')

def source_notice():
    return ("This site is independent and not endorsed by the U.S. National Library of Medicine or the NIH. The data may not be the most "
            "up to date or accurate version; check ClinicalTrials.gov for the current record. Some records may carry third-party copyright. "
            'See the <a href="https://clinicaltrials.gov/about-site/terms-conditions">ClinicalTrials.gov terms and conditions</a>. '
            'Our code is MIT-licensed; the data is not covered by that licence.')

def pct(x, d=0): return "–" if x is None else f"{x*100:.{d}f}%"

def bars(table, title):
    """Horizontal bars of stop rate with 95% interval whiskers. Small groups are hatched."""
    if table.empty: return "<p class='mut'>No data.</p>"
    W, LBL, H = 760, 190, 30; h = H * len(table) + 34; x = lambda v: LBL + v * (W - LBL - 60)
    s = [f"<svg viewBox='0 0 {W} {h}' role='img' aria-label='{e(title)}' width='100%'>",
         "<defs><pattern id='hat' width='6' height='6' patternUnits='userSpaceOnUse' patternTransform='rotate(45)'>"
         "<rect width='3' height='6' fill='var(--a)' opacity='.45'/></pattern></defs>"]
    for t in (0, .25, .5, .75, 1):
        s.append(f"<line x1='{x(t)}' x2='{x(t)}' y1='0' y2='{h-22}' stroke='var(--line)'/><text x='{x(t)}' y='{h-6}' text-anchor='middle' class='mut'>{int(t*100)}%</text>")
    for i, r in enumerate(table.itertuples()):
        y = i * H + 6; fill = "url(#hat)" if r.small else "var(--a)"
        s.append(f"<text x='{LBL-8}' y='{y+15}' text-anchor='end'>{e(r.group[:28])} (n={r.n})</text>"
                 f"<rect x='{LBL}' y='{y}' width='{max(x(r.rate)-LBL,1)}' height='20' fill='{fill}' rx='3'/>"
                 f"<line x1='{x(r.lo)}' x2='{x(r.hi)}' y1='{y+10}' y2='{y+10}' stroke='var(--ink)' stroke-width='1.5'/>"
                 f"<text x='{x(r.hi)+6}' y='{y+15}'>{pct(r.rate)}</text>")
    return "".join(s) + "</svg>"

def hbars(pairs, title, color="var(--b)"):
    if not pairs: return "<p class='mut'>No data.</p>"
    W, LBL, H = 760, 220, 28; m = max(v for _, v in pairs) or 1
    s = [f"<svg viewBox='0 0 {W} {H*len(pairs)+6}' role='img' aria-label='{e(title)}' width='100%'>"]
    for i, (k, v) in enumerate(pairs):
        y = i * H + 4; w = v / m * (W - LBL - 70)
        s.append(f"<text x='{LBL-8}' y='{y+15}' text-anchor='end'>{e(k)}</text><rect x='{LBL}' y='{y}' width='{max(w,1)}' height='18' fill='{color}' rx='3'/><text x='{LBL+w+6}' y='{y+14}'>{v:g}</text>")
    return "".join(s) + "</svg>"

def card(big, small): return f"<div class='card'><b>{big}</b><span>{small}</span></div>"

def india_table(c):
    rows = [("Trials with sites listed", "trials", lambda v: f"{v:,}"), ("Trials with a final outcome", "closed", lambda v: f"{v:,}"),
            ("Stopped early", "stop_rate", pct), ("Industry-sponsored", "industry_share", pct), ("Randomised", "randomised_share", pct),
            ("Have posted results", "results_share", pct), ("Median planned size", "median_enrollment", lambda v: f"{v:,.0f}"),
            ("Most common phase", "top_phase", str)]
    r = c["regions"]
    out = "<table><tr><th>&nbsp;</th><th class='n'>India</th><th class='n'>Rest of world</th></tr>"
    for label, key, f in rows:
        cells = [f(r[k][key]) if k in r and r[k][key] is not None else "–" for k in ("India", "Rest of world")]
        if key == "stop_rate":
            cells = [f"{cells[i]} <span class='mut'>({pct(r[k]['lo'])}–{pct(r[k]['hi'])})</span>" for i, k in enumerate(("India", "Rest of world")) if k in r]
        out += f"<tr><td>{label}</td>" + "".join(f"<td class='n'>{x}</td>" for x in cells) + "</tr>"
    return out + "</table>"

def render(df, qa, idmap, R, src):
    closed_n = int(df.status.isin(["COMPLETED", "TERMINATED", "WITHDRAWN"]).sum()); stopped = int(df.stopped.sum())
    ind = R["india"]; m = R["model"]
    india_note = ("<div class='note'><b>Small sample.</b> India has fewer than 30 trials with a final outcome here, so its numbers carry wide uncertainty "
                  "(the bracketed ranges). Treat differences from the rest of the world as hints, not findings.</div>") if ind["india_small"] else ""
    if m["has_signal"]:
        imp = hbars([(k, round(v, 3)) for k, v in m["importance"][:8]], "What helps predict early stops", "var(--a)")
        aucs = ", ".join(f"{k}: {v:.2f}" for k, v in m["cv_auc"].items())
        strength = "weak" if max(m["cv_auc"].values()) < 0.7 else "moderate"
        model = (f"<div class='note'><b>A {strength} pattern.</b> Two models were compared; <b>{e(m['best'])}</b> did best (cross-validated AUC — {aucs}; 0.5 is a coin flip, 1.0 is perfect). "
                 f"Trial features explain only part of why trials stop. The bars show which features the model relied on most.</div>{imp}")
    elif m["verdict"] == "insufficient data":
        model = "<div class='note'>Too few stopped trials to model reliably.</div>"
    else:
        aucs = ", ".join(f"{k}: {v:.2f}" for k, v in m["cv_auc"].items())
        model = f"<div class='note'><b>No reliable pattern.</b> Both models did barely better than chance (AUC — {aucs}; 0.5 is a coin flip), so we don't show feature rankings.</div>"
    reg = idmap.registry.value_counts()
    reasons = hbars([(r.reason, int(r.n)) for r in R["reasons"].itertuples()], "Why trials stopped")
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>IBD clinical trials — why they stop, and how India compares</title><style>{CSS}</style></head><body><main>
<h1>IBD clinical trials: why they stop, and how India compares</h1>
<p class="sub">{source_line(src)} Covers Crohn's disease, ulcerative colitis and IBD. Prototype built by an automatic pipeline.</p>
<div class="cards">{card(f"{len(df):,}", "trials analysed")}{card(f"{closed_n:,}", "have a final outcome")}{card(pct(stopped/closed_n), "of those stopped early")}
{card(f"{ind['regions'].get('India', {}).get('trials', 0):,}", "have an Indian site")}</div>
<h2>How often trials stop early</h2><p class="sub">Share of finished trials that were terminated or withdrawn. Whiskers are 95% intervals; hatched bars have fewer than 30 trials.</p>
<div class="panel"><b>By phase</b>{bars(R['by_phase'], 'Stop rate by phase')}</div>
<div class="panel"><b>By sponsor type</b>{bars(R['by_sponsor'], 'Stop rate by sponsor type')}</div>
<div class="panel"><b>By disease</b>{bars(R['by_disease'], 'Stop rate by disease')}</div>
<h2>Why they stop</h2><p class="sub">Sponsors' free-text reasons, grouped into standard categories ({qa['stopped_without_reason']} stopped trials gave no reason).</p>
<div class="panel">{reasons}</div>
<h2>India vs the rest of the world</h2>{india_note}<div class="panel">{india_table(ind)}
<p class="mut" style="margin:8px 0 0">{ind['excluded_no_site']} trials list no site and are left out of this comparison. Many Indian trials are registered only in CTRI and are not here.</p></div>
<h2>Can a model predict which trials stop?</h2>
<div class="note"><b>Association, not cause.</b> Even where a model finds a pattern, it shows what goes along with stopping, not what makes trials stop.</div>
<div class="panel">{model}</div>
<h2>Reference numbers across registries</h2><p class="sub">Each trial's other IDs are kept in <code>data/clean/id_map.csv</code> so records can be matched across registries.</p>
<div class="panel"><table><tr><th>Registry</th><th class="n">Reference numbers</th></tr>{"".join(f"<tr><td>{e(k)}</td><td class='n'>{v:,}</td></tr>" for k, v in reg.items())}</table>
<p class="mut" style="margin:8px 0 0">{qa['trials_with_ctri_id']} trials carry a CTRI (India) number.</p></div>
<footer>{source_notice()}<br><br>Data quality: {qa['missing_start_year']} trials lack a start year, {qa['missing_enrollment']} lack a planned size, {qa['no_country_listed']} list no country. Prototype — not for clinical or regulatory decisions.</footer>
</main></body></html>"""
