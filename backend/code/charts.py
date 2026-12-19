import html
import math

WIDTH = 640


def _esc(text):
    return html.escape(str(text))


def _fmt(value):
    return f"{value:.1f}".rstrip("0").rstrip(".") if isinstance(value, float) else str(value)


def _legend(series, y=16, x=0):
    out = []
    for cls, name in series:
        out.append(f'<rect class="{cls}" x="{x}" y="{y - 10}" width="12" height="12"/>'
                   f'<text x="{x + 18}" y="{y}">{_esc(name)}</text>')
        x += 30 + 6.4 * len(name)
    return "".join(out)


def _bar(cls, x, y, w, h, tip, round_end=False):
    r = min(4, w) if round_end else 0
    d = (f"M{x:.1f},{y:.1f} H{x + w - r:.1f} Q{x + w:.1f},{y:.1f} {x + w:.1f},{y + r:.1f} V{y + h - r:.1f} "
         f"Q{x + w:.1f},{y + h:.1f} {x + w - r:.1f},{y + h:.1f} H{x:.1f} Z")
    return f'<path class="{cls}" d="{d}"><title>{_esc(tip)}</title></path>'


def pies(label, charts, fit=False):
    r = 70
    top = 34 if any(title for title, _ in charts) else 8
    width = WIDTH
    if fit:
        widest = max(len(name) for _, slices in charts for _, name, _ in slices)
        width = len(charts) * (2 * r + 4 + 36 + 6.4 * widest + 12)
    cell = width / len(charts)
    out = [f'<svg class="chart" viewBox="0 0 {width:.0f} {top + 2 * r + 16}" role="img" aria-label="{_esc(label)}">']
    for k, (title, slices) in enumerate(charts):
        cx, cy = k * cell + r + 4, top + r
        total = sum(v for _, _, v in slices) or 1
        if title:
            out.append(f'<text class="value" x="{k * cell + 4:.1f}" y="16">{_esc(title)}</text>')
        angle = -math.pi / 2
        for n, (cls, name, value) in enumerate(slices):
            share = value / total
            end = angle + 2 * math.pi * share
            x1, y1 = cx + r * math.cos(angle), cy + r * math.sin(angle)
            x2, y2 = cx + r * math.cos(end), cy + r * math.sin(end)
            tip = f"{title + ': ' if title else ''}{_fmt(value)} {name}, {share:.0%}"
            if share >= 0.999:
                out.append(f'<circle class="{cls}" cx="{cx:.1f}" cy="{cy:.1f}" r="{r}"><title>{_esc(tip)}</title></circle>')
            elif value:
                out.append(f'<path class="{cls} slice" d="M{cx:.1f},{cy:.1f} L{x1:.1f},{y1:.1f} A{r},{r} 0 '
                           f'{int(share > 0.5)} 1 {x2:.1f},{y2:.1f} Z"><title>{_esc(tip)}</title></path>')
            y = cy - 22 + n * 40
            out.append(f'<rect class="{cls}" x="{cx + r + 18:.1f}" y="{y - 10:.1f}" width="12" height="12"/>'
                       f'<text class="value" x="{cx + r + 36:.1f}" y="{y:.1f}">{_fmt(value)} ({share:.0%})</text>'
                       f'<text x="{cx + r + 36:.1f}" y="{y + 15:.1f}">{_esc(name)}</text>')
            angle = end
    out.append("</svg>")
    return "".join(out)


def stacked_area(label, years, series, provisional=(), short=None, words=None):
    left, right, top, plot_h, bottom = 34, 120, 34, 200, 24
    totals = [sum(values[k] for _, _, values in series) for k in range(len(years))]
    peak = max(totals, default=0) or 1
    step = next(s for s in (1, 2, 5, 10, 20, 25, 50, 100, 200, 500, 1000) if peak / s <= 5)
    top_value = step * -(-peak // step)
    base, plot_w = top + plot_h, WIDTH - left - right
    xs = [left + plot_w * k / (len(years) - 1) for k in range(len(years))] if len(years) > 1 else [left]

    def y_of(v):
        return base - v / top_value * plot_h

    out = [f'<svg class="chart" viewBox="0 0 {WIDTH} {base + bottom}" role="img" aria-label="{_esc(label)}">',
           _legend([(cls, name) for cls, name, _ in series], x=left)]
    value = 0
    while value <= top_value:
        y = y_of(value)
        out.append(f'<line class="{"axis" if value == 0 else "grid"}" x1="{left}" y1="{y:.1f}" x2="{left + plot_w}" '
                   f'y2="{y:.1f}"/><text x="{left - 6}" y="{y + 4:.1f}" text-anchor="end">{value}</text>')
        value += step
    for x, year in zip(xs, years):
        out.append(f'<text x="{x:.1f}" y="{base + 17}" text-anchor="middle">{year}</text>')

    lower = [0.0] * len(years)
    edges, ends = [], []
    for cls, name, values in series:
        upper = [lo + v for lo, v in zip(lower, values)]
        pts = [f"{x:.1f},{y_of(v):.1f}" for x, v in zip(xs, upper)]
        back = [f"{x:.1f},{y_of(v):.1f}" for x, v in reversed(list(zip(xs, lower)))]
        out.append(f'<polygon class="band {cls}" points="{" ".join(pts + back)}"/>')
        edges.append((cls, " ".join(pts)))
        ends.append([(short or {}).get(name, name), (y_of(lower[-1]) + y_of(upper[-1])) / 2, values[-1]])
        lower = upper
    for k, (cls, pts) in enumerate(edges):
        if k < len(edges) - 1:
            out.append(f'<polyline class="gap" points="{pts}"/>')
        out.append(f'<polyline class="edge {cls}" points="{pts}"/>')

    for k in range(1, len(ends)):
        ends[k][1] = min(ends[k][1], ends[k - 1][1] - 15)
    for name, y, last in ends:
        out.append(f'<text x="{xs[-1] + 8:.1f}" y="{y + 4:.1f}"><tspan class="value">{_fmt(last)}</tspan> {_esc(name)}</text>')

    band = plot_w / max(len(years) - 1, 1)
    for k, (x, year) in enumerate(zip(xs, years)):
        parts = ", ".join(f"{_fmt(values[k])} {name}" for _, name, values in series)
        words = words or {"total": "total", "incomplete": "list still being completed"}
        note = " ({})".format(words["incomplete"]) if year in provisional else ""
        total_word = words["total"]
        out.append(f'<rect class="hit" x="{max(x - band / 2, left):.1f}" y="{top}" '
                   f'width="{min(band, x + band / 2 - left, left + plot_w - x + band / 2):.1f}" height="{plot_h}">'
                   f'<title>{year}{note}: {parts}; {total_word} {_fmt(totals[k])}</title></rect>')
    out.append("</svg>")
    return "".join(out)


def lines(label, title, years, series, top_value, words):
    width, left, right, top, plot_h, bottom = 360, 44, 62, 26, 150, 22
    plot_w, base = width - left - right, top + plot_h
    xs = {y: left + plot_w * k / max(len(years) - 1, 1) for k, y in enumerate(years)}
    y_of = lambda v: base - v / top_value * plot_h
    step = next(s for s in (500, 1000, 2000, 2500, 5000) if top_value / s <= 4)
    out = [f'<svg class="chart" viewBox="0 0 {width} {base + bottom}" role="img" aria-label="{_esc(label)}">',
           f'<text class="value" x="{left}" y="14">{_esc(title)}</text>']
    v = 0
    while v <= top_value:
        out.append(f'<line class="{"axis" if v == 0 else "grid"}" x1="{left}" y1="{y_of(v):.1f}" x2="{left + plot_w}" y2="{y_of(v):.1f}"/>'
                   f'<text x="{left - 5}" y="{y_of(v) + 4:.1f}" text-anchor="end">{_fmt(v)}</text>')
        v += step
    for y in years:
        if y % 2 == 0 or y == years[-1] or y == years[0]:
            out.append(f'<text x="{xs[y]:.1f}" y="{base + 16}" text-anchor="middle">{y}</text>')
    ends = []
    for cls, name, points in series:
        pts = [(y, points[y]) for y in years if y in points]
        if not pts:
            continue
        out.append(f'<polyline class="line {cls}" points="{" ".join(f"{xs[y]:.1f},{y_of(v):.1f}" for y, (v, _) in pts)}"/>')
        for y, (v, hollow) in pts:
            tip = f"{name} {y}: {_fmt(v)} {words['papers']}" + (f" ({words['no_aff']})" if hollow else "")
            out.append(f'<circle class="pt {cls}{" hollow" if hollow else ""}" cx="{xs[y]:.1f}" cy="{y_of(v):.1f}" r="3.6"><title>{_esc(tip)}</title></circle>')
        ends.append([name, y_of(pts[-1][1][0]), xs[pts[-1][0]]])
    ends.sort(key=lambda e: e[1])
    for k in range(1, len(ends)):
        ends[k][1] = max(ends[k][1], ends[k - 1][1] + 13)
    for name, y, x in ends:
        out.append(f'<text x="{x + 7:.1f}" y="{y + 4:.1f}">{_esc(name)}</text>')
    out.append("</svg>")
    return "".join(out)


def cdf(label, values, words):
    width, left, right, top, plot_h, bottom = 640, 40, 14, 16, 200, 42
    values = sorted(values)
    n = len(values) or 1
    peak = max(values, default=0) or 1
    step = words.get("step") or next(s for s in (0.5, 1, 2, 5, 10) if peak / s <= 6)
    top_x = words.get("top") or step * -(-peak // step)
    plot_w, base = width - left - right, top + plot_h
    x_of = lambda v: left + v / top_x * plot_w
    y_of = lambda share: base - share * plot_h
    out = [f'<svg class="chart" viewBox="0 0 {width} {base + bottom}" role="img" aria-label="{_esc(label)}">']
    for share in (0, 0.25, 0.5, 0.75, 1):
        y = y_of(share)
        out.append(f'<line class="{"axis" if share == 0 else "grid"}" x1="{left}" y1="{y:.1f}" x2="{left + plot_w}" '
                   f'y2="{y:.1f}"/><text x="{left - 6}" y="{y + 4:.1f}" text-anchor="end">{share:.0%}</text>')
    v = 0.0
    while v <= top_x + 1e-9:
        out.append(f'<text x="{x_of(v):.1f}" y="{base + 17}" text-anchor="middle">{_fmt(round(v, 2))}</text>')
        v += step
    out.append(f'<text x="{left + plot_w / 2:.1f}" y="{base + 36}" text-anchor="middle">{_esc(words["x"])}</text>')
    pts, prev = [f"{x_of(0):.1f},{y_of(0):.1f}"], 0.0
    for k, v in enumerate(values):
        pts.append(f"{x_of(v):.1f},{y_of(prev):.1f}")
        prev = (k + 1) / n
        pts.append(f"{x_of(v):.1f},{y_of(prev):.1f}")
    pts.append(f"{x_of(top_x):.1f},{y_of(1):.1f}")
    out.append(f'<polyline class="cdf-line{words.get("cls", "")}" points="{" ".join(pts)}"/>')
    for k, v in enumerate(values):
        if k + 1 < len(values) and values[k + 1] == v:
            continue
        share = (k + 1) / n
        tip = words["tip"].format(count=k + 1, share=f"{share:.0%}", score=_fmt(v))
        out.append(f'<circle class="cdf-dot{words.get("cls", "")}" cx="{x_of(v):.1f}" cy="{y_of(share):.1f}" r="7"><title>{_esc(tip)}</title></circle>')
    out.append("</svg>")
    return "".join(out)


def columns(label, years, values, tip):
    left, right, top, plot_h, bottom = 34, 10, 24, 160, 24
    peak = max(values, default=0) or 1
    step = next(s for s in (1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 5000, 10000) if peak / s <= 5)
    top_value = step * -(-peak // step)
    base, plot_w = top + plot_h, WIDTH - left - right
    band = plot_w / max(len(years), 1)
    bar = min(28, band * 0.6)
    out = [f'<svg class="chart" viewBox="0 0 {WIDTH} {base + bottom}" role="img" aria-label="{_esc(label)}">']
    value = 0
    while value <= top_value:
        y = base - value / top_value * plot_h
        out.append(f'<line class="{"axis" if value == 0 else "grid"}" x1="{left}" y1="{y:.1f}" x2="{WIDTH - right}" y2="{y:.1f}"/>'
                   f'<text x="{left - 6}" y="{y + 4:.1f}" text-anchor="end">{value}</text>')
        value += step
    for k, (year, n) in enumerate(zip(years, values)):
        cx = left + band * (k + 0.5)
        h = n / top_value * plot_h
        if n:
            r = min(4, h)
            x, y = cx - bar / 2, base - h
            d = (f"M{x:.1f},{base} V{y + r:.1f} Q{x:.1f},{y:.1f} {x + r:.1f},{y:.1f} H{x + bar - r:.1f} "
                 f"Q{x + bar:.1f},{y:.1f} {x + bar:.1f},{y + r:.1f} V{base} Z")
            out.append(f'<path class="v1" d="{d}"><title>{_esc(tip.format(year=year, n=n))}</title></path>')
            out.append(f'<text class="value" x="{cx:.1f}" y="{y - 5:.1f}" text-anchor="middle">{n}</text>')
        if len(years) <= 14 or k % 2 == len(years) % 2 - 1 or k == len(years) - 1:
            out.append(f'<text x="{cx:.1f}" y="{base + 17}" text-anchor="middle">{year}</text>')
    out.append("</svg>")
    return "".join(out)


def violet(v):
    return round(min(1.0, max(0.1, (v - 1.5) / 2)), 2)


def histogram(label, values, words, width_bin=0.5):
    width, left, right, top, plot_h, bottom = 640, 40, 14, 40, 176, 42
    lo = int(min(values, default=1)) if values else 1
    hi = -(-int(max(values, default=4) * 100) // 100) if values else 4
    hi = max(hi, lo + 1)
    edges = [lo + k * width_bin for k in range(int((hi - lo) / width_bin) + 1)]
    counts = [0] * (len(edges) - 1)
    step = int(width_bin * 100)
    for v in values:
        k = min((int(round(v * 100)) - lo * 100) // step, len(counts) - 1)
        counts[k] += 1
    peak = max(counts, default=0) or 1
    ystep = next(s for s in (1, 2, 5, 10, 20) if peak / s <= 5)
    top_y = ystep * -(-peak // ystep)
    plot_w, base = width - left - right, top + plot_h
    x_of = lambda v: left + (v - lo) / (hi - lo) * plot_w
    y_of = lambda n: base - n / top_y * plot_h
    out = [f'<svg class="chart" viewBox="0 0 {width} {base + bottom}" role="img" aria-label="{_esc(label)}">']
    n = 0
    while n <= top_y:
        out.append(f'<line class="{"axis" if n == 0 else "grid"}" x1="{left}" y1="{y_of(n):.1f}" x2="{left + plot_w}" '
                   f'y2="{y_of(n):.1f}"/><text x="{left - 6}" y="{y_of(n) + 4:.1f}" text-anchor="end">{n}</text>')
        n += ystep
    for e in edges:
        out.append(f'<text x="{x_of(e):.1f}" y="{base + 17}" text-anchor="middle">{_fmt(e)}</text>')
    out.append(f'<text x="{left + plot_w / 2:.1f}" y="{base + 36}" text-anchor="middle">{_esc(words["x"])}</text>')
    labels = []
    for k, c in enumerate(counts):
        if not c:
            continue
        x0, x1 = x_of(edges[k]) + 2, x_of(edges[k + 1]) - 2
        y = y_of(c)
        mid = (edges[k] + edges[k + 1]) / 2
        tip = words["tip"].format(count=c, lo=_fmt(edges[k]), hi=_fmt(edges[k + 1]))
        out.append(f'<rect class="hist-bar" x="{x0:.1f}" y="{y:.1f}" width="{x1 - x0:.1f}" height="{base - y:.1f}" '
                   f'style="fill: rgba(150, 100, 230, {violet(mid)})"><title>{_esc(tip)}</title></rect>')
        labels.append(f'<text class="hist-count" x="{(x0 + x1) / 2:.1f}" y="{y - 5:.1f}" text-anchor="middle">{c}</text>')
    if values:
        s = sorted(values)
        med = (s[len(s) // 2] + s[(len(s) - 1) // 2]) / 2
        mx = x_of(med)
        text = _esc(words["median"].format(score=_fmt(round(med, 2))))
        half = len(text) * 3.6
        tx = min(max(mx, left + half), width - right - half)
        out.append(f'<line class="hist-median" x1="{mx:.1f}" y1="18" x2="{mx:.1f}" y2="{base:.1f}"><title>{text}</title></line>')
        out.append(f'<text class="hist-median-label" x="{tx:.1f}" y="13" text-anchor="middle">{text}</text>')
    out.extend(labels)
    out.append("</svg>")
    return "".join(out)
