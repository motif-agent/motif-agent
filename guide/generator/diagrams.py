def _text_width(text, ascii_px=6.9, wide_px=11.6):
    return sum(wide_px if ord(ch) > 0x2E80 else ascii_px for ch in text)


def badges_svg(items, x0, y0, width, height=20, gap=6, row_gap=7):
    out, x, y = [], x0, y0
    for item in items:
        w = _text_width(item) + 16
        if x + w > x0 + width:
            x, y = x0, y + height + row_gap
        out.append(f'<rect x="{x:.1f}" y="{y}" width="{w:.1f}" height="{height}" rx="10" class="bdg"/>'
                   f'<text x="{x + w / 2:.1f}" y="{y + 14}" class="bdg-t">{E(item)}</text>')
        x += w + gap
    return "".join(out), y + height


def sequence_svg(lanes, messages, label):
    lane_w, top, step = 128, 56, 34
    width = lane_w * len(lanes) + 20
    height = top + step * len(messages) + 40
    xs = {name: 10 + lane_w * i + lane_w / 2 for i, name in enumerate(lanes)}
    parts = [f'<figure class="diagram"><svg viewBox="0 0 {width} {height}" role="img" aria-label="{E(label)}">',
             '<defs><marker id="sq" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" class="ah"/></marker></defs>']
    for name, x in xs.items():
        parts.append(f'<rect x="{x - 56:.1f}" y="10" width="112" height="30" rx="6" class="bx"/><text x="{x:.1f}" y="30" class="t-c">{E(name)}</text>'
                     f'<path d="M{x:.1f} 40 V{height - 14}" class="life"/>')
    for i, (src, dst, text, kind) in enumerate(messages):
        y = top + step * i + 14
        x1, x2 = xs[src], xs[dst]
        if kind == "note":
            parts.append(f'<rect x="{min(x1, x2) - 54:.1f}" y="{y - 13}" width="{abs(x2 - x1) + 108:.1f}" height="22" rx="4" class="note-b"/>'
                         f'<text x="{(x1 + x2) / 2:.1f}" y="{y + 2}" class="t-s">{E(text)}</text>')
            continue
        if src == dst:
            parts.append(f'<path d="M{x1:.1f} {y} h28 v12 h-26" class="ar" marker-end="url(#sq)"/>'
                         f'<text x="{x1 + 34:.1f}" y="{y + 10}" class="t-s2">{E(text)}</text>')
            continue
        dash = " dash" if kind == "reply" else ""
        end = x2 - 4 if x2 > x1 else x2 + 4
        parts.append(f'<path d="M{x1:.1f} {y} H{end:.1f}" class="ar{dash}" marker-end="url(#sq)"/>'
                     f'<text x="{(x1 + x2) / 2:.1f}" y="{y - 5}" class="t-s">{E(text)}</text>')
    parts.append("</svg><figcaption>실선은 호출, 점선은 응답입니다. 회색 띠는 그 구간에서 일어나는 내부 처리입니다.</figcaption></figure>")
    return "".join(parts)


def flow_svg(nodes, label, caption):
    cx, top, gap, width, hw = 250, 20, 26, 780, 178
    parts, y, prev_bottom = [], top, None
    defs = '<defs><marker id="fl" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" class="ah"/></marker></defs>'
    for node in nodes:
        kind, text = node[0], node[1]
        h = 56 if kind == "if" else 38
        if prev_bottom is not None:
            parts.append(f'<path d="M{cx} {prev_bottom} V{y - 2}" class="ar" marker-end="url(#fl)"/>')
            if kind == "if":
                pass
        if kind == "if":
            parts.append(f'<path d="M{cx} {y} L{cx + hw} {y + h / 2} L{cx} {y + h} L{cx - hw} {y + h / 2} Z" class="dia"/>'
                         f'<text x="{cx}" y="{y + h / 2 + 4}" class="t-c">{E(text)}</text>')
            no_text, no_label = node[2], node[3] if len(node) > 3 else "아니오"
            parts.append(f'<path d="M{cx + hw} {y + h / 2} H{516}" class="ar" marker-end="url(#fl)"/>'
                         f'<text x="{cx + hw + 8}" y="{y + h / 2 - 6}" class="t-s2">{E(no_label)}</text>'
                         f'<rect x="520" y="{y + h / 2 - 17}" width="250" height="34" rx="6" class="stop"/>'
                         f'<text x="645" y="{y + h / 2 + 4}" class="t-c">{E(no_text)}</text>'
                         f'<text x="{cx + 6}" y="{y + h + 16}" class="t-s2">예</text>')
            prev_bottom = y + h
            y += h + gap + 6
        else:
            cls = "okb" if kind == "end" else "bx"
            parts.append(f'<rect x="{cx - 170}" y="{y}" width="340" height="{h}" rx="{19 if kind in ("start", "end") else 6}" class="{cls}"/>'
                         f'<text x="{cx}" y="{y + h / 2 + 4}" class="t-c">{E(text)}</text>')
            prev_bottom = y + h
            y += h + gap
    height = y + 4
    return (f'<figure class="diagram"><svg viewBox="0 0 {width} {height}" role="img" aria-label="{E(label)}">' + defs
            + "".join(parts) + f"</svg><figcaption>{caption}</figcaption></figure>")
