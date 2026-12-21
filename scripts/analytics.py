#!/usr/bin/env python3
"""Generate a self-hosted, animated GitHub analytics dashboard (analytics.svg).

Data sources (no secrets needed):
  * https://github.com/users/<user>/contributions   -> public contribution calendar
  * https://api.github.com (optional GITHUB_TOKEN)   -> repos, stars, followers, languages
Usage: python3 scripts/analytics.py <github-user> <output.svg>
The file is only rewritten when the underlying data changed (hash guard),
so scheduled runs do not create noisy commits.
"""
import sys, os, re, json, hashlib, datetime as dt, urllib.request

USER = sys.argv[1] if len(sys.argv) > 1 else "avezchilmai"
OUT = sys.argv[2] if len(sys.argv) > 2 else "analytics.svg"
TOKEN = os.environ.get("GITHUB_TOKEN", "")

# ---------------- palette ----------------
BG="#070B09"; PANEL="#0C130F"; PANEL2="#101A14"; BORDER="#1A2E22"; BORDER2="#23412F"
G="#0FBF3E"; GL="#5FD580"; GD="#0A7A2B"; DEEP="#0A2E16"; TXT="#E6F0E9"; DIM="#7F9487"; AMBER="#E0A83A"; TEAL="#19B5A5"; RED="#E5534B"
LEVELS=["#101A14","#0A3D18","#0A5C20","#0A8F2E","#0FBF3E"]
SANS="'Segoe UI',-apple-system,BlinkMacSystemFont,'Helvetica Neue',Arial,sans-serif"
MONO="'SFMono-Regular',Consolas,'Liberation Mono','Courier New',monospace"

def http(url, api=False):
    h = {"User-Agent": "analytics-svg-generator"}
    if api:
        h["Accept"] = "application/vnd.github+json"
        if TOKEN: h["Authorization"] = f"Bearer {TOKEN}"
    with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=30) as r:
        return r.read().decode("utf-8")

# ---------------- contribution calendar ----------------
def load_calendar():
    html = http(f"https://github.com/users/{USER}/contributions")
    tips = {}
    for m in re.finditer(r'<tool-tip[^>]*\bfor="([^"]+)"[^>]*>([^<]*)', html):
        t = m.group(2).strip(); n = re.match(r"(\d+) contribution", t)
        tips[m.group(1)] = int(n.group(1)) if n else 0
    days = []
    for m in re.finditer(r'<td\b[^>]*ContributionCalendar-day[^>]*>', html):
        tag = m.group(0)
        d = re.search(r'data-date="([\d-]+)"', tag); lv = re.search(r'data-level="(\d)"', tag); i = re.search(r'\bid="([^"]+)"', tag)
        if not d: continue
        days.append((d.group(1), int(lv.group(1)) if lv else 0, tips.get(i.group(1), 0) if i else 0))
    days.sort()
    return days

def streaks(days):
    counts = [c for _, _, c in days]; best = cur = 0
    for c in counts:
        cur = cur + 1 if c > 0 else 0; best = max(best, cur)
    i = len(counts) - 1
    if i >= 0 and counts[i] == 0: i -= 1       # today may still be in progress
    now = 0
    while i >= 0 and counts[i] > 0: now += 1; i -= 1
    return now, best

# ---------------- REST (optional) ----------------
def load_commits(repos):
    out = []
    for r in sorted([r for r in repos if not r.get("fork")], key=lambda r: r.get("pushed_at") or "", reverse=True)[:4]:
        try:
            for c in json.loads(http(f"https://api.github.com/repos/{USER}/{r['name']}/commits?author={USER}&per_page=5", True)):
                out.append({"sha": c["sha"][:7], "repo": r["name"], "msg": (c["commit"]["message"].splitlines() or [""])[0], "when": c["commit"]["author"]["date"]})
        except Exception as e:
            print("commits unavailable:", e, file=sys.stderr)
    out.sort(key=lambda x: x["when"], reverse=True)
    return out[:5]

def load_profile():
    info = {"repos": None, "stars": None, "followers": None, "langs": [], "commits": []}
    try:
        u = json.loads(http(f"https://api.github.com/users/{USER}", True))
        info["repos"] = u.get("public_repos"); info["followers"] = u.get("followers")
        repos = json.loads(http(f"https://api.github.com/users/{USER}/repos?per_page=100&type=owner", True))
        info["stars"] = sum(r.get("stargazers_count", 0) for r in repos)
        info["commits"] = load_commits(repos)
        agg = {}
        for r in repos:
            if r.get("fork"): continue
            try:
                for k, v in json.loads(http(f"https://api.github.com/repos/{USER}/{r['name']}/languages", True)).items(): agg[k] = agg.get(k, 0) + v
            except Exception: pass
        tot = sum(agg.values()) or 1
        info["langs"] = [(k, v / tot * 100) for k, v in sorted(agg.items(), key=lambda kv: -kv[1])[:5]]
    except Exception as e:
        print("REST unavailable:", e, file=sys.stderr)
    return info

# ---------------- build ----------------
days = load_calendar()
if not days: sys.exit("no contribution data found")
prof = load_profile()
total = sum(c for _, _, c in days); active = sum(1 for _, _, c in days if c > 0)
cur_s, best_s = streaks(days)
bd = max(days, key=lambda x: x[2]); best_day = (bd[2], bd[0])
first = dt.date.fromisoformat(days[0][0]); wd0 = (first.weekday() + 1) % 7
def pos(date):
    d = dt.date.fromisoformat(date); off = (d - first).days + wd0
    return off // 7, off % 7
ncols = pos(days[-1][0])[0] + 1
weekly = [0] * ncols; weekday = [0] * 7
for d, lv, c in days:
    col, row = pos(d); weekly[col] += c; weekday[row] += c
streak_dates = set()
i = len(days) - 1
if days[i][2] == 0: i -= 1
while i >= 0 and days[i][2] > 0: streak_dates.add(days[i][0]); i -= 1

payload = {"days": days, "prof": prof}
dhash = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:16]
SNAKE_OUT = os.path.join(os.path.dirname(os.path.abspath(OUT)), "snake.svg")
if os.path.exists(OUT) and os.path.exists(SNAKE_OUT) and f"data-hash:{dhash}" in open(OUT, encoding="utf-8").read():
    print("data unchanged, nothing to do"); sys.exit(0)

now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
def esc(s): return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
W = 1000; H = 622
# KPI tiles
def fmt(v): return "--" if v is None else str(v)
kpis = [("CONTRIBUTIONS", total, "last 365 days"), ("ACTIVE DAYS", active, f"{active/len(days)*100:.0f}% of days"),
        ("CURRENT STREAK", cur_s, "days in a row"), ("LONGEST STREAK", best_s, "days in a row"),
        ("BEST DAY", best_day[0], best_day[1][5:]), ("REPOS / STARS", f"{fmt(prof['repos'])} / {fmt(prof['stars'])}", "public repos / stars")]
kw = (968 - 5 * 10) / 6; kp = ""
for i, (lab, val, sub) in enumerate(kpis):
    x = 16 + i * (kw + 10)
    kp += f'<g class="fi" style="animation-delay:{.1+i*.08:.2f}s"><rect class="kb" x="{x:.1f}" y="64" width="{kw:.1f}" height="76" rx="10" style="animation-delay:{i*1.1:.1f}s"/>'
    kp += f'<text x="{x+14:.1f}" y="86" font-size="9.5" fill="{DIM}" letter-spacing="1.6">{lab}</text>'
    kp += f'<text x="{x+14:.1f}" y="118" font-size="27" font-weight="700" fill="{TXT}">{esc(val)}</text>'
    kp += f'<text x="{x+14:.1f}" y="132" class="mono" font-size="9.5" fill="{GL}">{esc(sub)}</text></g>'
# heatmap
gx, gy, st = 52, 208, 17
cells = ""; today = days[-1][0]
for d, lv, c in days:
    col, row = pos(d); x = gx + col * st; y = gy + row * st
    dl = col * 0.016 + row * 0.02
    extra = ""
    if d in streak_dates: extra = f'<rect x="{x-1}" y="{y-1}" width="16" height="16" rx="3.5" fill="none" stroke="{GL}" stroke-opacity=".55" class="cl" style="animation-delay:{dl+.4:.2f}s"/>'
    cells += f'<rect class="cl" x="{x}" y="{y}" width="14" height="14" rx="3" fill="{LEVELS[lv]}" style="animation-delay:{dl:.2f}s"/>{extra}'
    if d == today: cells += f'<rect class="today" x="{x-2}" y="{y-2}" width="18" height="18" rx="4" fill="none" stroke="{TXT}" stroke-width="1.4"/>'
    if d == bd[1] and bd[2] > 0: cells += f'<rect x="{x-2}" y="{y-2}" width="18" height="18" rx="4" fill="none" stroke="{AMBER}" stroke-width="1.5"/>'
months = ""; last_m = None
for d, lv, c in days:
    col, row = pos(d); m = d[5:7]
    if row == 0 and m != last_m and col < ncols - 1:
        months += f'<text x="{gx+col*st}" y="198" class="mono" font-size="9.5" fill="{DIM}">{dt.date.fromisoformat(d).strftime("%b")}</text>'; last_m = m
dayl = "".join(f'<text x="{gx-10}" y="{gy+r*st+11}" text-anchor="end" class="mono" font-size="9" fill="{DIM}">{n}</text>' for r, n in [(1, "Mon"), (3, "Wed"), (5, "Fri")])
legend = f'<text x="{gx}" y="340" class="mono" font-size="9.5" fill="{DIM}">Less</text>' + "".join(f'<rect x="{gx+32+k*18}" y="329" width="14" height="14" rx="3" fill="{c}"/>' for k, c in enumerate(LEVELS)) + f'<text x="{gx+32+5*18+4}" y="340" class="mono" font-size="9.5" fill="{DIM}">More</text>' 
# weekly area chart
n = min(26, len(weekly)); wk = weekly[-n:]; mx = max(max(wk), 1)
ax0, ax1, ay0, ay1 = 70, 462, 404, 528
pts = [(ax0 + i * (ax1 - ax0) / max(n - 1, 1), ay1 - (v / mx) * (ay1 - ay0)) for i, v in enumerate(wk)]
line = "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in pts)
area = line + f" L{pts[-1][0]:.1f},{ay1} L{pts[0][0]:.1f},{ay1} Z"
grid = "".join(f'<line x1="{ax0}" y1="{ay1-(ay1-ay0)*k/3:.1f}" x2="{ax1}" y2="{ay1-(ay1-ay0)*k/3:.1f}" stroke="{BORDER}" stroke-dasharray="2 4"/><text x="{ax0-8}" y="{ay1-(ay1-ay0)*k/3+3:.1f}" text-anchor="end" class="mono" font-size="9" fill="{DIM}">{round(mx*k/3)}</text>' for k in range(4))
pk = max(range(n), key=lambda i: wk[i]); px, py = pts[pk]
dots = "".join(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="2.4" fill="{BG}" stroke="{GL}" stroke-width="1.4" class="cl" style="animation-delay:{1.2+i*.04:.2f}s"/>' for i, (x, y) in enumerate(pts) if wk[i] > 0)
xl = ""
for i in range(0, n, 5):
    wd = first + dt.timedelta(days=7 * (ncols - n + i) - wd0)
    xl += f'<text x="{pts[i][0]:.1f}" y="546" text-anchor="middle" class="mono" font-size="9" fill="{DIM}">{wd.strftime("%b %d")}</text>'
# languages
langs = prof["langs"]; lg = ""
if langs:
    C = 2 * 3.14159265 * 44; cum = 0; cols_ = [G, GL, TEAL, AMBER, GD]
    for k, (nm, p) in enumerate(langs):
        ln = max(C * p / 100 - 2, 1)
        lg += f'<circle cx="572" cy="466" r="44" fill="none" stroke="{cols_[k]}" stroke-width="13" stroke-dasharray="0 {C:.1f}" transform="rotate({-90+cum*3.6:.1f} 572 466)"><animate attributeName="stroke-dasharray" from="0 {C:.1f}" to="{ln:.1f} {C-ln:.1f}" dur="1s" begin="{.6+k*.2:.1f}s" fill="freeze"/></circle>'
        lg += f'<rect x="636" y="{424+k*22}" width="9" height="9" rx="2" fill="{cols_[k]}"/><text x="652" y="{433+k*22}" font-size="11" fill="{TXT}">{esc(nm[:11])}</text><text x="736" y="{433+k*22}" text-anchor="end" class="mono" font-size="10" fill="{GL}">{p:.0f}%</text>'
        cum += p
    lg += f'<text x="572" y="470" text-anchor="middle" font-size="18" font-weight="700" fill="{TXT}">{len(langs)}</text><text x="572" y="483" text-anchor="middle" font-size="8.5" fill="{DIM}" letter-spacing="1.5">LANGS</text>'
else:
    lg = (f'<g class="spin"><circle cx="572" cy="466" r="44" fill="none" stroke="{GD}" stroke-width="2" stroke-dasharray="6 8"/></g>'
          f'<circle cx="572" cy="466" r="30" fill="none" stroke="{BORDER2}" stroke-dasharray="2 5"/>'
          f'<text x="572" y="463" text-anchor="middle" class="mono" font-size="9" fill="{GL}">NO CODE</text><text x="572" y="476" text-anchor="middle" class="mono" font-size="9" fill="{GL}">YET</text>'
          f'<text x="636" y="446" font-size="11" fill="{TXT}">Awaiting first repo</text><text x="636" y="464" class="mono" font-size="9.5" fill="{DIM}">push code and this</text><text x="636" y="478" class="mono" font-size="9.5" fill="{DIM}">donut lights up on</text><text x="636" y="492" class="mono" font-size="9.5" fill="{DIM}">the next sync</text>')
# weekday bars
wmx = max(max(weekday), 1); bars = ""; wl = "SMTWTFS"; top_i = max(range(7), key=lambda i: weekday[i])
for i in range(7):
    h = max(weekday[i] / wmx * 112, 2); x = 778 + i * 29; y = 528 - h
    bars += f'<rect class="gr" x="{x}" y="{y:.1f}" width="20" height="{h:.1f}" rx="4" fill="{G if i==top_i else GD}" style="animation-delay:{.5+i*.1:.1f}s"/>'
    bars += f'<text x="{x+10}" y="{y-6:.1f}" text-anchor="middle" class="mono" font-size="9" fill="{GL if i==top_i else DIM}">{weekday[i]}</text><text x="{x+10}" y="544" text-anchor="middle" class="mono" font-size="9.5" fill="{DIM}">{wl[i]}</text>'

svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">
<!-- data-hash:{dhash} -->
<defs>
 <pattern id="dots" width="22" height="22" patternUnits="userSpaceOnUse"><circle cx="2" cy="2" r="1" fill="{G}" fill-opacity=".10"/></pattern>
 <linearGradient id="ar" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{G}" stop-opacity=".38"/><stop offset="1" stop-color="{G}" stop-opacity="0"/></linearGradient>
 <linearGradient id="bm" x1="0" x2="1"><stop offset="0" stop-color="{G}" stop-opacity="0"/><stop offset=".5" stop-color="{G}" stop-opacity=".22"/><stop offset="1" stop-color="{G}" stop-opacity="0"/></linearGradient>
 <clipPath id="hm"><rect x="{gx-4}" y="{gy-4}" width="{ncols*st+8}" height="{7*st+8}"/></clipPath>
</defs>
<style>
 text{{font-family:{SANS}}}.mono{{font-family:{MONO}}}
 .ttl{{font-size:11px;fill:{GL};letter-spacing:2.5px;font-weight:600}}
 .fi{{opacity:0;transform:translateY(8px);animation:fi .6s ease-out forwards}}@keyframes fi{{to{{opacity:1;transform:none}}}}
 .kb{{fill:{PANEL};stroke:{BORDER};stroke-width:1.1;animation:kb 7s ease-in-out infinite}}
 @keyframes kb{{0%{{stroke:{G};fill:{DEEP}}}8%{{stroke:{G};fill:{DEEP}}}14%,100%{{stroke:{BORDER};fill:{PANEL}}}}}
 .cl{{opacity:0;animation:cl .4s forwards}}@keyframes cl{{to{{opacity:1}}}}
 .today{{animation:td 1.6s ease-in-out infinite}}@keyframes td{{50%{{opacity:.25}}}}
 .beam{{animation:bm 6s linear infinite}}@keyframes bm{{from{{transform:translateX({gx-80}px)}}to{{transform:translateX({gx+ncols*st}px)}}}}
 .draw{{stroke-dasharray:1000;stroke-dashoffset:1000;animation:dr 2.2s .4s ease-out forwards}}@keyframes dr{{to{{stroke-dashoffset:0}}}}
 .fade{{opacity:0;animation:cl 1s 1.2s forwards}}
 .gr{{transform-box:fill-box;transform-origin:bottom;transform:scaleY(0);animation:gr .9s cubic-bezier(.2,.8,.2,1) forwards}}@keyframes gr{{to{{transform:scaleY(1)}}}}
 .live{{animation:lv 2s ease-in-out infinite}}@keyframes lv{{50%{{opacity:.3}}}}
 .spin{{transform-box:fill-box;transform-origin:center;animation:sp 20s linear infinite}}@keyframes sp{{to{{transform:rotate(360deg)}}}}
 .pulse{{transform-box:fill-box;transform-origin:center;animation:pl 2.2s ease-out infinite}}@keyframes pl{{0%{{transform:scale(1);opacity:.8}}100%{{transform:scale(3);opacity:0}}}}
</style>
<rect x=".5" y=".5" width="{W-1}" height="{H-1}" rx="16" fill="{BG}" stroke="{BORDER}"/>
<rect x=".5" y=".5" width="{W-1}" height="{H-1}" rx="16" fill="url(#dots)"/>
<circle class="live" cx="34" cy="30" r="4.5" fill="{G}"/>
<text x="48" y="35" font-size="12" font-weight="600" fill="{GL}" letter-spacing="3">ANALYTICS  //  LIVE TELEMETRY  //  @{esc(USER)}</text>
<text x="{W-24}" y="35" text-anchor="end" class="mono" font-size="10.5" fill="{DIM}" letter-spacing="1.2">SYNCED {now}  |  AUTO-REFRESH 3H</text>
<line x1="24" y1="50" x2="{W-24}" y2="50" stroke="{BORDER}"/>
{kp}
<rect x="16" y="152" width="968" height="196" rx="12" fill="{PANEL}" stroke="{BORDER}"/>
<text class="ttl" x="36" y="176">CONTRIBUTION GRAPH</text>
<text x="964" y="176" text-anchor="end" class="mono" font-size="10" fill="{DIM}">{total} contributions  |  ringed = current streak  |  amber = best day</text>
{months}{dayl}{cells}
<g clip-path="url(#hm)"><rect class="beam" x="0" y="{gy-4}" width="80" height="{7*st+8}" fill="url(#bm)"/></g>
{legend}

<rect x="16" y="362" width="466" height="206" rx="12" fill="{PANEL}" stroke="{BORDER}"/>
<text class="ttl" x="36" y="386">WEEKLY ACTIVITY  //  LAST {n} WEEKS</text>
{grid}
<path class="fade" d="{area}" fill="url(#ar)"/>
<path class="draw" pathLength="1000" d="{line}" fill="none" stroke="{GL}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>
{dots}
<circle class="pulse" cx="{pts[-1][0]:.1f}" cy="{pts[-1][1]:.1f}" r="3.5" fill="{G}"/><circle cx="{pts[-1][0]:.1f}" cy="{pts[-1][1]:.1f}" r="3.5" fill="{G}"/>
<g class="fade"><line x1="{px:.1f}" y1="{py:.1f}" x2="{px:.1f}" y2="{ay1}" stroke="{AMBER}" stroke-dasharray="2 3"/><circle cx="{px:.1f}" cy="{py:.1f}" r="4" fill="{AMBER}"/><text x="{px:.1f}" y="{py-9:.1f}" text-anchor="middle" class="mono" font-size="9.5" fill="{AMBER}">peak {wk[pk]}</text></g>
{xl}

<rect x="498" y="362" width="250" height="206" rx="12" fill="{PANEL}" stroke="{BORDER}"/>
<text class="ttl" x="518" y="386">LANGUAGES</text>
{lg}

<rect x="764" y="362" width="220" height="206" rx="12" fill="{PANEL}" stroke="{BORDER}"/>
<text class="ttl" x="784" y="386">WEEKDAY PROFILE</text>
{bars}

<rect x="16" y="582" width="968" height="28" rx="8" fill="{PANEL}" stroke="{BORDER}"/>
<circle class="live" cx="34" cy="596" r="3.5" fill="{G}"/>
<text x="46" y="600" class="mono" font-size="10" fill="{DIM}">source: github.com public contribution graph + REST API</text>
<text x="968" y="600" text-anchor="end" class="mono" font-size="10" fill="{GL}" letter-spacing="1.2">refreshed every 3 hours by GitHub Actions  |  hash {dhash}</text>
</svg>'''
open(OUT, "w", encoding="utf-8").write(svg)
print("analytics written:", OUT, "| total", total, "| streak", cur_s, best_s, "| hash", dhash)


# =====================================================================
#  SNAKE  --  custom forensic contribution scanner (snake.svg)
# =====================================================================
ST, GX, GY = 17, 52, 122
cellmap = {pos(d): (d, lv, c) for d, lv, c in days}
order = []
for col in range(ncols):
    for row in (range(7) if col % 2 == 0 else range(6, -1, -1)):
        if (col, row) in cellmap: order.append((col, row))
NC = len(order); DT = 0.06; MOVE = NC * DT; TT = MOVE / 0.88
idx = {cr: i for i, cr in enumerate(order)}
ccx = lambda col: GX + col * ST + 7
ccy = lambda row: GY + row * ST + 7
spath = "M" + " L".join(f"{ccx(c)},{ccy(r)}" for c, r in order)
def fr(t): return f"{min(t / TT, 0.97):.4f}"
act = [(idx[pos(d)], d, c) for d, lv, c in days if c > 0]; act.sort()
A = len(act)
keep_fx = set(i for i, d, c in sorted(act, key=lambda a: -a[2])[:120])
pop = set(i for i, d, c in sorted(act, key=lambda a: -a[2])[:12])
SH = f'<animate attributeName="opacity" dur="{TT:.2f}s" repeatCount="indefinite"'
cells = ""; fx = ""
for d, lv, c in days:
    col, row = pos(d); x, y = GX + col * ST, GY + row * ST; i = idx[(col, row)]
    if c > 0:
        f = fr(i * DT)
        cells += (f'<rect x="{x}" y="{y}" width="14" height="14" rx="3" fill="{LEVELS[lv]}"><animate attributeName="fill" dur="{TT:.2f}s" repeatCount="indefinite" calcMode="discrete" '
                  f'values="{LEVELS[lv]};#0A1510;#0A1510;{LEVELS[lv]}" keyTimes="0;{f};0.975;1"/></rect>')
        if i in keep_fx:
            a, b = i * DT / TT, (i * DT + 1.1) / TT
            fx += f'<rect x="{x-1}" y="{y-1}" width="16" height="16" rx="3.5" fill="none" stroke="{AMBER}" stroke-width="1.4" opacity="0">{SH} calcMode="discrete" values="0;1;0;0" keyTimes="0;{f};0.975;1"/></rect>'
            fx += (f'<circle cx="{x+7}" cy="{y+7}" r="8" fill="none" stroke="{AMBER}" opacity="0"><animate attributeName="r" dur="{TT:.2f}s" repeatCount="indefinite" values="8;8;28;28" keyTimes="0;{a:.4f};{b:.4f};1"/>'
                   f'<animate attributeName="opacity" dur="{TT:.2f}s" repeatCount="indefinite" values="0;0;.9;0;0" keyTimes="0;{a:.4f};{a+.0004:.4f};{b:.4f};1"/></circle>')
        if i in pop:
            a, b = i * DT / TT, (i * DT + 1.8) / TT
            fx += (f'<text x="{x+7}" y="{y-4}" text-anchor="middle" class="mono" font-size="11" font-weight="700" fill="{AMBER}" opacity="0">+{c}'
                   f'<animate attributeName="opacity" dur="{TT:.2f}s" repeatCount="indefinite" values="0;0;1;0;0" keyTimes="0;{a:.4f};{a+.0004:.4f};{b:.4f};1"/>'
                   f'<animate attributeName="y" dur="{TT:.2f}s" repeatCount="indefinite" values="{y-4};{y-4};{y-24};{y-24}" keyTimes="0;{a:.4f};{b:.4f};1"/></text>')
    else:
        cells += f'<rect x="{x}" y="{y}" width="14" height="14" rx="3" fill="{LEVELS[0]}"/>'
    if d == days[-1][0]: cells += f'<rect class="today" x="{x-2}" y="{y-2}" width="18" height="18" rx="4" fill="none" stroke="{TXT}" stroke-width="1.3"/>'
# month + weekday labels
mlab = ""; lm = None
for d, lv, c in days:
    col, row = pos(d)
    if row == 0 and d[5:7] != lm and col < ncols - 1:
        mlab += f'<text x="{GX+col*ST}" y="{GY-10}" class="mono" font-size="9.5" fill="{DIM}">{dt.date.fromisoformat(d).strftime("%b")}</text>'; lm = d[5:7]
mlab += "".join(f'<text x="{GX-10}" y="{GY+r*ST+11}" text-anchor="end" class="mono" font-size="9" fill="{DIM}">{n}</text>' for r, n in [(1, "Mon"), (3, "Wed"), (5, "Fri")])
# the snake
SEG = 9; snake = ""
for k in range(SEG - 1, -1, -1):
    sz = 14 if k == 0 else max(6, 13 - k); col_ = GL if k == 0 else G; op = 1 if k == 0 else max(.28, .95 - k * .09)
    body = (f'<rect x="{-sz/2}" y="{-sz/2}" width="{sz}" height="{sz}" rx="{4 if k==0 else 3}" fill="{col_}" fill-opacity="{op:.2f}"/>'
            + (f'<circle cx="3.5" cy="-3.6" r="1.7" fill="{BG}"/><circle cx="3.5" cy="3.6" r="1.7" fill="{BG}"/>' if k == 0 else ""))
    rot = ' rotate="auto"' if k == 0 else ""
    snake += (f'<g opacity="0"><animateMotion dur="{TT:.2f}s" begin="{k*DT:.2f}s" repeatCount="indefinite" calcMode="linear"{rot} keyPoints="0;1;1" keyTimes="0;0.88;1" path="{spath}"/>'
              f'<animate attributeName="opacity" dur="{TT:.2f}s" begin="{k*DT:.2f}s" repeatCount="indefinite" values="0;1;1;0;0" keyTimes="0;0.01;0.89;0.93;1"/>{body}</g>')
# counter
if A:
    S = min(A, 24); steps = sorted(set(round(s * A / S) for s in range(S + 1))); ctr = ""
    for j, kk in enumerate(steps):
        fs = 0 if kk == 0 else (act[kk - 1][0] * DT / TT)
        fe = 0.975 if j == len(steps) - 1 else (act[steps[j + 1] - 1][0] * DT / TT)
        vals, kts = ("1;0;0", f"0;{fe:.4f};1") if fs == 0 else ("0;1;0;0", f"0;{fs:.4f};{fe:.4f};1")
        ctr += f'<text x="{GX+900}" y="278" text-anchor="end" class="mono" font-size="10.5" fill="{AMBER}" opacity="{1 if fs==0 else 0}">evidence carved  {kk} / {A}<animate attributeName="opacity" dur="{TT:.2f}s" repeatCount="indefinite" calcMode="discrete" values="{vals}" keyTimes="{kts}"/></text>'
else:
    ctr = f'<text x="{GX+900}" y="278" text-anchor="end" class="mono" font-size="10.5" fill="{DIM}">no evidence yet</text>'
# latest activity
com = prof.get("commits") or []
def ago(iso):
    try:
        t = dt.datetime.fromisoformat(iso.replace("Z", "+00:00")); sec = (dt.datetime.now(dt.timezone.utc) - t).total_seconds()
        return f"{int(sec//86400)}d ago" if sec >= 86400 else (f"{int(sec//3600)}h ago" if sec >= 3600 else f"{max(int(sec//60),1)}m ago")
    except Exception: return iso[5:10]
if com: rows = [(c_["sha"], c_["repo"], c_["msg"], ago(c_["when"])) for c_ in com]; src = "source: GitHub REST API"
else:
    rows = [(hashlib.sha1(d.encode()).hexdigest()[:7], "contributions", f"{c} contribution{'s' if c!=1 else ''} recorded", d[5:]) for d, lv, c in reversed(days) if c > 0][:5]; src = "source: contribution graph"
if not rows: rows = [("0000000", "-", "no activity yet - push your first commit", "-")]
lg = ""
for k, (sha_, repo_, msg_, when_) in enumerate(rows):
    y = 358 + k * 27; msg_ = msg_ if len(msg_) <= 44 else msg_[:43] + "..."
    lg += (f'<g class="fi" style="animation-delay:{.4+k*.15:.2f}s"><circle cx="40" cy="{y-4}" r="4.5" fill="{BG}" stroke="{G if k else GL}" stroke-width="1.8"/>'
           + (f'<line x1="40" y1="{y+1}" x2="40" y2="{y+22}" stroke="{BORDER2}" stroke-width="1.5"/>' if k < len(rows) - 1 else "")
           + f'<text x="58" y="{y}" class="mono" font-size="10.5" fill="{AMBER}">{esc(sha_)}</text>'
           f'<text x="124" y="{y}" class="mono" font-size="10" fill="{DIM}">{esc(repo_[:16])}</text>'
           f'<text x="238" y="{y}" font-size="12.5" fill="{TXT}">{esc(msg_)}</text>'
           f'<text x="600" y="{y}" text-anchor="end" class="mono" font-size="10" fill="{GL}">{esc(when_)}</text></g>')
# last 14 days
last = days[-14:]; lmx = max(max(c for _, _, c in last), 1); bars = ""
for k, (d, lv, c) in enumerate(last):
    h = max(c / lmx * 96, 2); x = 654 + k * 23; top = c == max(cc for _, _, cc in last) and c > 0
    bars += (f'<rect class="gr" x="{x}" y="{476-h:.1f}" width="15" height="{h:.1f}" rx="3.5" fill="{G if top else GD}" style="animation-delay:{.5+k*.06:.2f}s"/>'
             + (f'<text x="{x+7.5}" y="{476-h-6:.1f}" text-anchor="middle" class="mono" font-size="9" fill="{GL if top else DIM}">{c}</text>' if c else "")
             + (f'<text x="{x+7.5}" y="492" text-anchor="middle" class="mono" font-size="8.5" fill="{DIM}">{d[8:]}</text>' if k % 2 == 0 else ""))
GW = ncols * ST
snake_svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="540" viewBox="0 0 1000 540">
<!-- data-hash:{dhash} -->
<defs>
 <pattern id="dots" width="22" height="22" patternUnits="userSpaceOnUse"><circle cx="2" cy="2" r="1" fill="{G}" fill-opacity=".10"/></pattern>
 <linearGradient id="bm" x1="0" x2="1"><stop offset="0" stop-color="{G}" stop-opacity="0"/><stop offset=".85" stop-color="{G}" stop-opacity=".20"/><stop offset="1" stop-color="{GL}" stop-opacity=".45"/></linearGradient>
 <clipPath id="gc"><rect x="{GX-4}" y="{GY-4}" width="{GW+8}" height="{7*ST+8}"/></clipPath>
</defs>
<style>
 text{{font-family:{SANS}}}.mono{{font-family:{MONO}}}
 .ttl{{font-size:11px;fill:{GL};letter-spacing:2.5px;font-weight:600}}
 .fi{{opacity:0;transform:translateY(6px);animation:fi .6s ease-out forwards}}@keyframes fi{{to{{opacity:1;transform:none}}}}
 .today{{animation:td 1.6s ease-in-out infinite}}@keyframes td{{50%{{opacity:.25}}}}
 .gr{{transform-box:fill-box;transform-origin:bottom;transform:scaleY(0);animation:gr .9s cubic-bezier(.2,.8,.2,1) forwards}}@keyframes gr{{to{{transform:scaleY(1)}}}}
 .live{{animation:lv 2s ease-in-out infinite}}@keyframes lv{{50%{{opacity:.3}}}}
 .cur{{animation:b 1s steps(1) infinite}}@keyframes b{{50%{{opacity:0}}}}
</style>
<rect x=".5" y=".5" width="999" height="539" rx="16" fill="{BG}" stroke="{BORDER}"/>
<rect x=".5" y=".5" width="999" height="539" rx="16" fill="url(#dots)"/>
<!-- title bar -->
<circle cx="26" cy="27" r="4.5" fill="{RED}"/><circle cx="44" cy="27" r="4.5" fill="{AMBER}"/><circle cx="62" cy="27" r="4.5" fill="{G}"/>
<text x="82" y="33" class="mono" font-size="15"><tspan fill="{G}" font-weight="700">root@avez_chilmai</tspan><tspan fill="{TXT}">:~# </tspan><tspan fill="{GL}">git log --graph --contributions</tspan><tspan class="cur" fill="{G}"> _</tspan></text>
<text x="974" y="32" text-anchor="end" class="mono" font-size="10" fill="{DIM}" letter-spacing="1.2">scanner v1  |  {NC} sectors  |  loop {TT:.0f}s</text>
<line x1="16" y1="48" x2="984" y2="48" stroke="{BORDER}"/>

<!-- scanner card -->
<rect x="16" y="60" width="968" height="232" rx="12" fill="{PANEL}" stroke="{BORDER}"/>
<text class="ttl" x="36" y="84">CONTRIBUTION SCANNER</text>
<text x="964" y="84" text-anchor="end" class="mono" font-size="10" fill="{DIM}">{total} contributions  |  amber = evidence carved  |  snake = read head</text>
{mlab}{cells}
<g clip-path="url(#gc)"><rect x="{GX-70}" y="{GY-4}" width="70" height="{7*ST+8}" fill="url(#bm)"><animate attributeName="x" dur="{TT:.2f}s" repeatCount="indefinite" values="{GX-70};{GX+GW};{GX+GW}" keyTimes="0;0.88;1"/></rect></g>
{fx}{snake}
<rect x="{GX}" y="258" width="{GW-4}" height="4" rx="2" fill="#13231a"/>
<rect x="{GX}" y="258" width="0" height="4" rx="2" fill="{G}"><animate attributeName="width" dur="{TT:.2f}s" repeatCount="indefinite" values="0;{GW-4};{GW-4}" keyTimes="0;0.88;1"/></rect>
<text x="{GX}" y="278" class="mono" font-size="10.5" fill="{DIM}">sector scan  /  read-only  /  write-block on</text>
{ctr}

<!-- latest activity -->
<rect x="16" y="304" width="616" height="196" rx="12" fill="{PANEL}" stroke="{BORDER}"/>
<text class="ttl" x="36" y="328">LATEST ACTIVITY  //  git log --oneline</text>
<text x="612" y="328" text-anchor="end" class="mono" font-size="9.5" fill="{DIM}">{src}</text>
{lg}

<!-- last 14 days -->
<rect x="648" y="304" width="336" height="196" rx="12" fill="{PANEL}" stroke="{BORDER}"/>
<text class="ttl" x="668" y="328">LAST 14 DAYS</text>
<line x1="654" y1="476" x2="976" y2="476" stroke="{BORDER2}"/>
{bars}

<rect x="16" y="508" width="968" height="22" rx="8" fill="{PANEL}" stroke="{BORDER}"/>
<circle class="live" cx="34" cy="519" r="3.5" fill="{G}"/>
<text x="46" y="523" class="mono" font-size="9.5" fill="{DIM}">custom snake  |  built from your public contribution graph  |  synced {now}</text>
<text x="968" y="523" text-anchor="end" class="mono" font-size="9.5" fill="{GL}">auto-refresh 3h  |  hash {dhash}</text>
</svg>"""
open(SNAKE_OUT, "w", encoding="utf-8").write(snake_svg)
print("snake written:", SNAKE_OUT, "| sectors", NC, "| active", A, "| loop", f"{TT:.1f}s")
