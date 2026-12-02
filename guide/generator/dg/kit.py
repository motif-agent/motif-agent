"""Small SVG drawing kit for Motif technical diagrams.

Every diagram is laid out by hand with explicit coordinates. The kit only supplies
shared shapes, orthogonal edges, arrow markers and text metrics so that all
diagrams use one visual system.
"""

from html import escape

NARROW = set("ijlft.,:;|!'()[]/\\ I`")
WIDE = set("mwMW@%")


def tw(text, size=13, mono=False):
    """Approximate rendered width of ``text`` in px."""
    if mono:
        return sum(size * (1.0 if ord(c) > 0x2E80 else 0.6) for c in text)
    total = 0.0
    for ch in text:
        if ord(ch) > 0x2E80:
            total += size * 0.98
        elif ch in NARROW:
            total += size * 0.30
        elif ch in WIDE:
            total += size * 0.86
        elif ch.isupper() or ch.isdigit():
            total += size * 0.64
        else:
            total += size * 0.56
    return total


def num(value):
    text = f"{value:.1f}".rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def pts(points):
    return " ".join(f"{num(x)},{num(y)}" for x, y in points)


def rounded(points, radius=8):
    """Orthogonal polyline with rounded corners."""
    if len(points) < 2:
        return ""
    d = [f"M{num(points[0][0])} {num(points[0][1])}"]
    for i in range(1, len(points) - 1):
        (x0, y0), (x1, y1), (x2, y2) = points[i - 1], points[i], points[i + 1]
        l1 = abs(x1 - x0) + abs(y1 - y0)
        l2 = abs(x2 - x1) + abs(y2 - y1)
        r = min(radius, l1 / 2, l2 / 2)
        if r < 0.5 or (x0 == x1 == x2) or (y0 == y1 == y2):
            d.append(f"L{num(x1)} {num(y1)}")
            continue
        ax = x1 - (x1 - x0) / l1 * r
        ay = y1 - (y1 - y0) / l1 * r
        bx = x1 + (x2 - x1) / l2 * r
        by = y1 + (y2 - y1) / l2 * r
        d.append(f"L{num(ax)} {num(ay)}Q{num(x1)} {num(y1)} {num(bx)} {num(by)}")
    d.append(f"L{num(points[-1][0])} {num(points[-1][1])}")
    return "".join(d)


class Box:
    def __init__(self, x, y, w, h, shape="rect"):
        self.x, self.y, self.w, self.h, self.shape = x, y, w, h, shape

    @property
    def cx(self):
        return self.x + self.w / 2

    @property
    def cy(self):
        return self.y + self.h / 2

    @property
    def r(self):
        return self.x + self.w

    @property
    def b(self):
        return self.y + self.h

    def pt(self, side, off=0):
        if side == "l":
            return (self.x, self.cy + off)
        if side == "r":
            return (self.r, self.cy + off)
        if side == "t":
            return (self.cx + off, self.y)
        if side == "b":
            return (self.cx + off, self.b)
        raise ValueError(side)


MARKERS = {
    "flow": "", "data": "data", "ok": "ok", "deny": "deny", "warn": "warn", "rec": "rec",
}


class Diagram:
    def __init__(self, key, width, height, title, summary, lang="en", min_width=None):
        self.key, self.w, self.h, self.title, self.summary = key, width, height, title, summary
        self.lang = lang
        self.min_width = min_width or width
        self.layers = {"region": [], "edge": [], "node": [], "label": [], "top": []}
        self.used = set()

    def add(self, layer, markup):
        self.layers[layer].append(markup)

    def text(self, x, y, value, cls="dg-s", anchor="start", mono=False, halo=None, layer="node", attrs=""):
        classes = cls + (" m" if mono and not cls.endswith(" m") else "")
        if halo:
            classes += f" dg-halo{' on-region' if halo == 'region' else ''}"
        anchor_attr = "" if anchor == "start" else f' text-anchor="{anchor}"'
        self.add(layer, f'<text x="{num(x)}" y="{num(y)}" class="{classes}"{anchor_attr}{attrs}>{escape(value)}</text>')

    def caption(self, x, y, value, anchor="start", ink=False):
        self.text(x, y, value, "dg-cap" + (" ink" if ink else ""), anchor)

    def region(self, x, y, w, h, title=None, kind="boundary", tag=None, rx=10, title_dy=18):
        classes = {"boundary": "dg-region", "trust": "dg-region trust", "group": "dg-region group",
                   "ext": "dg-region ext", "flat": "dg-region flat"}[kind]
        self.add("region", f'<rect x="{num(x)}" y="{num(y)}" width="{num(w)}" height="{num(h)}" rx="{rx}" class="{classes}"/>')
        if title:
            self.add("region", f'<text x="{num(x + 14)}" y="{num(y + title_dy)}" class="dg-cap{" ink" if kind == "trust" else ""}">{escape(title)}</text>')
        if tag:
            self.add("region", f'<text x="{num(x + w - 14)}" y="{num(y + title_dy)}" class="dg-cap" text-anchor="end">{escape(tag)}</text>')
        return Box(x, y, w, h)

    def node(self, x, y, w, h, title, sub=None, kind="comp", mono=False, sub_mono=True, bar=None, rx=6, align="c", badge=None, attrs=""):
        box = Box(x, y, w, h)
        cls = "dg-node" + ({"comp": "", "core": " core", "gate": " gate", "app": " app", "ext": " ext", "store": " store",
                            "ok": " ok", "bad": " bad", "warn": " warn", "info": " info", "quiet": " quiet"}[kind])
        self.add("node", f'<rect x="{num(x)}" y="{num(y)}" width="{num(w)}" height="{num(h)}" rx="{rx}" class="{cls}"/>')
        if bar:
            self.add("node", f'<rect x="{num(x)}" y="{num(y + 7)}" width="3" height="{num(h - 14)}" rx="1.5" class="dg-bar {bar}"/>')
        self._label(box, title, sub, mono, sub_mono, align, bar, attrs)
        if badge is not None:
            self.badge(x - 1, y - 1, badge)
        return box

    def _label(self, box, title, sub, mono, sub_mono, align, bar=None, attrs=""):
        anchor = "middle" if align == "c" else "start"
        tx = box.cx if align == "c" else box.x + 16
        if sub:
            self.text(tx, box.cy - 4, title, "dg-t" + (" m" if mono else ""), anchor, mono, attrs=attrs)
            self.text(tx, box.cy + 12, sub, "dg-s", anchor, sub_mono and _codey(sub))
        else:
            self.text(tx, box.cy + 4.5, title, "dg-t" + (" m" if mono else ""), anchor, mono, attrs=attrs)

    def badge(self, x, y, number, r=9):
        self.add("top", f'<circle cx="{num(x)}" cy="{num(y)}" r="{r}" class="dg-badge"/>'
                        f'<text x="{num(x)}" y="{num(y + 3.7)}" class="dg-badge-t" text-anchor="middle">{number}</text>')

    def decision(self, cx, cy, w, h, text, sub=None):
        box = Box(cx - w / 2, cy - h / 2, w, h, "diamond")
        self.add("node", f'<path d="M{num(cx)} {num(cy - h / 2)}L{num(cx + w / 2)} {num(cy)}L{num(cx)} {num(cy + h / 2)}L{num(cx - w / 2)} {num(cy)}Z" class="dg-node core" stroke-linejoin="round"/>')
        if sub:
            self.text(cx, cy - 3, text, "dg-t m", "middle", True)
            self.text(cx, cy + 13, sub, "dg-s", "middle")
        else:
            self.text(cx, cy + 4.5, text, "dg-t m", "middle", True)
        return box

    def term(self, x, y, w, h, text, tone="ok", mono=True, sub=None, attrs=""):
        box = Box(x, y, w, h)
        self.add("node", f'<rect x="{num(x)}" y="{num(y)}" width="{num(w)}" height="{num(h)}" rx="{num(h / 2)}" class="dg-node {tone}"/>')
        if sub:
            self.text(box.cx, box.cy - 2, text, "dg-t m", "middle", mono)
            self.text(box.cx, box.cy + 12, sub, "dg-s", "middle")
        else:
            self.text(box.cx, box.cy + 4.5, text, "dg-t m", "middle", mono, attrs=attrs)
        return box

    def store(self, x, y, w, h, title, sub=None):
        box = Box(x, y, w, h)
        ry = 6
        self.add("node",
                 f'<path d="M{num(x)} {num(y + ry)}V{num(y + h - ry)}A{num(w / 2)} {ry} 0 0 0 {num(x + w)} {num(y + h - ry)}V{num(y + ry)}'
                 f'A{num(w / 2)} {ry} 0 0 0 {num(x)} {num(y + ry)}Z" class="dg-node store"/>'
                 f'<path d="M{num(x)} {num(y + ry)}A{num(w / 2)} {ry} 0 0 0 {num(x + w)} {num(y + ry)}" class="dg-node store" style="fill:none"/>')
        base = y + ry + (h - 2 * ry) / 2
        if sub:
            self.text(box.cx, base + 1, title, "dg-t", "middle")
            self.text(box.cx, base + 16, sub, "dg-s", "middle", _codey(sub))
        else:
            self.text(box.cx, base + 4.5, title, "dg-t", "middle")
        return box

    def edge(self, points, kind="flow", end=True, start=False, label=None, lx=None, ly=None, anchor="middle",
             mono=True, tone=None, halo=True, radius=8):
        cls = "dg-e" + ("" if kind == "flow" else f" {kind}")
        marker_kind = MARKERS.get(kind, "")
        ends = ""
        if end:
            ends += f' marker-end="url(#{self.key}-ah{("-" + marker_kind) if marker_kind else ""})"'
            self.used.add(marker_kind)
        if start:
            ends += f' marker-start="url(#{self.key}-ah{("-" + marker_kind) if marker_kind else ""}-s)"'
            self.used.add(marker_kind + "-s")
        self.add("edge", f'<path d="{rounded(points, radius)}" class="{cls}"{ends}/>')
        if label:
            if lx is None:
                (ax, ay), (bx, by) = _longest(points)
                lx, ly = (ax + bx) / 2, (ay + by) / 2
                if ay == by:
                    ly -= 7
                else:
                    lx += 9
                    anchor = "start"
                    ly += 4
            cls_l = "dg-l" + (f" {tone}" if tone else "")
            self.text(lx, ly, label, cls_l, anchor, mono, halo=halo, layer="label")

    def label(self, x, y, value, anchor="middle", mono=True, tone=None, halo=True):
        self.text(x, y, value, "dg-l" + (f" {tone}" if tone else ""), anchor, mono, halo=halo, layer="label")

    def legend(self, x, y, items, gap=22):
        """items: (kind, text). Draws a one-line legend of edge styles."""
        cx = x
        for kind, text in items:
            cls = "dg-e" + ("" if kind == "flow" else f" {kind}")
            mk = MARKERS.get(kind, "")
            self.used.add(mk)
            self.add("top", f'<path d="M{num(cx)} {num(y)}H{num(cx + 28)}" class="{cls}" marker-end="url(#{self.key}-ah{("-" + mk) if mk else ""})"/>')
            self.text(cx + 36, y + 4, text, "dg-s", "start", layer="top")
            cx += 36 + tw(text, 11.5) + gap

    def group(self, cls):
        return _Group(self, cls)

    def _defs(self):
        out = []
        for kind in sorted(self.used):
            base = kind.removesuffix("-s")
            reverse = kind.endswith("-s")
            suffix = (f"-{base}" if base else "") + ("-s" if reverse else "")
            cls = "dg-ah" + (f" {base}" if base else "")
            if reverse:
                out.append(f'<marker id="{self.key}-ah{suffix}" viewBox="0 0 10 10" refX="1" refY="5" markerWidth="8" markerHeight="8" markerUnits="userSpaceOnUse" orient="auto"><path d="M9 1.5L1 5L9 8.5Z" class="{cls}"/></marker>')
            else:
                out.append(f'<marker id="{self.key}-ah{suffix}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" markerUnits="userSpaceOnUse" orient="auto"><path d="M1 1.5L9 5L1 8.5Z" class="{cls}"/></marker>')
        return "<defs>" + "".join(out) + "</defs>"

    def svg(self, extra_style="", standalone=False, bg=False):
        if standalone:
            size = f' xmlns="http://www.w3.org/2000/svg" width="{num(self.w)}" height="{num(self.h)}"'
        else:
            size = f' style="min-width:{num(self.min_width)}px;max-width:{num(self.w)}px"'
        head = f'<svg viewBox="0 0 {num(self.w)} {num(self.h)}" role="img" aria-labelledby="{self.key}-t {self.key}-d"{size}>'
        body = [head, f'<title id="{self.key}-t">{escape(self.title)}</title><desc id="{self.key}-d">{escape(self.summary)}</desc>']
        if extra_style:
            body.append(f"<style>{extra_style}</style>")
        body.append(self._defs())
        if bg:
            body.append(f'<rect x=".5" y=".5" width="{num(self.w - 1)}" height="{num(self.h - 1)}" rx="12" class="dg-canvas"/>')
        for layer in ("region", "edge", "node", "label", "top"):
            body.extend(self.layers[layer])
        body.append("</svg>")
        return "".join(body)


def _codey(text):
    return any(c in text for c in "._()/=[]#") or text.islower() and " " not in text


def _longest(points):
    best, length = None, -1
    for a, b in zip(points, points[1:]):
        n = abs(a[0] - b[0]) + abs(a[1] - b[1])
        if n > length:
            best, length = (a, b), n
    return best


class Sequence:
    """Sequence diagram with lifelines, activations and fragments."""

    def __init__(self, diagram, lanes, left, pitch, top=16, head_h=44, head_w=None, bottom=None):
        self.d = diagram
        self.pos = {}
        self.head_h, self.top = head_h, top
        self.bottom = bottom if bottom is not None else diagram.h - 14
        self.boxes = {}
        for index, lane in enumerate(lanes):
            key, title, sub, kind = lane
            cx = left + pitch * index + pitch / 2
            w = head_w or pitch - 18
            self.pos[key] = cx
            self.boxes[key] = diagram.node(cx - w / 2, top, w, head_h, title, sub, kind)
            diagram.add("region", f'<path d="M{num(cx)} {num(top + head_h)}V{num(self.bottom)}" class="dg-life"/>')

    def x(self, key, off=0):
        return self.pos[key] + off

    def activate(self, key, y1, y2, core=False, off=0, w=9):
        x = self.pos[key] + off
        self.d.add("edge", f'<rect x="{num(x - w / 2)}" y="{num(y1)}" width="{w}" height="{num(y2 - y1)}" rx="2" class="dg-act{" core" if core else ""}"/>')

    def msg(self, src, dst, y, label=None, kind="flow", src_off=0, dst_off=0, mono=True, tone=None, below=False):
        x1, x2 = self.pos[src] + src_off, self.pos[dst] + dst_off
        direction = 1 if x2 > x1 else -1
        x1 += 4.5 * direction if src_off == 0 else 0
        x2 -= 4.5 * direction if dst_off == 0 else 0
        dashed = "reply" if kind == "reply" else kind
        self.d.edge([(x1, y), (x2, y)], dashed if dashed != "reply" else "reply", label=label,
                    lx=(x1 + x2) / 2, ly=y + (14 if below else -6), mono=mono, tone=tone)

    def self_call(self, key, y, label, kind="flow", w=34, h=16, mono=True, off=0):
        x = self.pos[key] + off + 4.5
        self.d.edge([(x, y), (x + w, y), (x + w, y + h), (x + 5, y + h)], kind, label=label, lx=x + w + 8, ly=y + h / 2 + 4,
                    anchor="start", mono=mono, radius=6)

    def frame(self, x1, x2, y1, y2, tag, label=None):
        self.d.add("region", f'<rect x="{num(x1)}" y="{num(y1)}" width="{num(x2 - x1)}" height="{num(y2 - y1)}" rx="4" class="dg-frame"/>')
        tw_ = tw(tag, 10.5) + 14
        self.d.add("top", f'<path d="M{num(x1)} {num(y1)}H{num(x1 + tw_)}V{num(y1 + 14)}L{num(x1 + tw_ - 6)} {num(y1 + 20)}H{num(x1)}Z" class="dg-frame-tag"/>'
                          f'<text x="{num(x1 + 7)}" y="{num(y1 + 14)}" class="dg-cap ink" style="letter-spacing:.04em">{escape(tag)}</text>')
        if label:
            self.d.text(x1 + tw_ + 8, y1 + 14, label, "dg-l", "start", True, layer="top")

    def divider(self, x1, x2, y, label=None):
        self.d.add("region", f'<path d="M{num(x1)} {num(y)}H{num(x2)}" class="dg-div"/>')
        if label:
            self.d.text(x1 + 8, y + 15, label, "dg-l", "start", True, layer="top")


class _Group:
    """Wrap everything drawn inside the block in <g class=...> on each layer."""

    def __init__(self, diagram, cls):
        self.d, self.cls = diagram, cls

    def __enter__(self):
        self.marks = {layer: len(items) for layer, items in self.d.layers.items()}
        return self

    def __exit__(self, *exc):
        for layer, items in self.d.layers.items():
            start = self.marks[layer]
            if len(items) > start:
                items[start:] = [f'<g class="{self.cls}">' + "".join(items[start:]) + "</g>"]
