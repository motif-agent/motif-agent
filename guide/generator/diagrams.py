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
