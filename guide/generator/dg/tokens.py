import re

LIGHT = {
    "bg": "#ffffff", "surface": "#ffffff", "region": "#f8f8f7", "line": "#dedcd7", "stroke": "#a9a8a2",
    "ink": "#171717", "ink2": "#5b5a55", "ink3": "#8b8a84",
    "accent": "#0b6ec5", "accent_tint": "#eaf3fc",
    "ok": "#1c6b45", "ok_tint": "#e8f4ed", "bad": "#b42318", "bad_tint": "#fdecea",
    "warn": "#8a4b0c", "warn_tint": "#fcf1dc",
}
DARK = {
    "bg": "#0b0b0b", "surface": "#151515", "region": "#101010", "line": "#2c2c2c", "stroke": "#525252",
    "ink": "#f2f2f2", "ink2": "#a9a9a9", "ink3": "#7b7b7b",
    "accent": "#6cb2f0", "accent_tint": "#102233",
    "ok": "#7fd1a2", "ok_tint": "#10241a", "bad": "#ff9d94", "bad_tint": "#2a1412",
    "warn": "#e8c27a", "warn_tint": "#292010",
}

FONT_SANS = 'system-ui, -apple-system, "Segoe UI", "Apple SD Gothic Neo", "Malgun Gothic", "Noto Sans KR", Helvetica, Arial, sans-serif'
FONT_MONO = 'ui-monospace, SFMono-Regular, "SF Mono", Menlo, Consolas, "Liberation Mono", monospace'


def variables(palette, scope):
    body = ";".join(f"--dg-{key.replace('_', '-')}:{value}" for key, value in palette.items())
    return f"{scope}{{{body}}}"


RULES = """
.dg-canvas{fill:var(--dg-bg);stroke:var(--dg-line);stroke-width:1}
.dg-region{fill:var(--dg-region);stroke:var(--dg-line);stroke-width:1}
.dg-region.trust{stroke:var(--dg-ink3);stroke-width:1.25}
.dg-region.group{fill:none;stroke-dasharray:4 4}
.dg-region.ext{fill:none;stroke-dasharray:1.5 4;stroke-linecap:round}
.dg-region.flat{fill:var(--dg-bg)}
.dg-node{fill:var(--dg-surface);stroke:var(--dg-stroke);stroke-width:1.25}
.dg-node.core{stroke:var(--dg-ink);stroke-width:1.5}
.dg-node.gate{fill:var(--dg-accent-tint);stroke:var(--dg-accent);stroke-width:1.5}
.dg-node.app{fill:var(--dg-region);stroke:var(--dg-ink3)}
.dg-node.ext{fill:none;stroke:var(--dg-ink3);stroke-dasharray:4 3}
.dg-node.store{fill:var(--dg-region);stroke:var(--dg-stroke)}
.dg-node.ok{fill:var(--dg-ok-tint);stroke:var(--dg-ok)}
.dg-node.bad{fill:var(--dg-bad-tint);stroke:var(--dg-bad)}
.dg-node.warn{fill:var(--dg-warn-tint);stroke:var(--dg-warn)}
.dg-node.info{fill:var(--dg-accent-tint);stroke:var(--dg-accent)}
.dg-node.quiet{fill:var(--dg-region);stroke:var(--dg-stroke)}
.dg-bar{fill:var(--dg-accent)}
.dg-bar.ok{fill:var(--dg-ok)}.dg-bar.bad{fill:var(--dg-bad)}.dg-bar.warn{fill:var(--dg-warn)}.dg-bar.ink{fill:var(--dg-ink)}
.dg-cap{fill:var(--dg-ink3);font-size:11px;font-weight:600;letter-spacing:.07em;text-transform:uppercase}
.dg-cap.ink{fill:var(--dg-ink2)}
.dg-t{fill:var(--dg-ink);font-size:13.5px;font-weight:600}
.dg-t.m{font-size:13px;font-weight:600}
.dg-s{fill:var(--dg-ink2);font-size:12px}
.dg-l{fill:var(--dg-ink2);font-size:12px}
.dg-l.ink{fill:var(--dg-ink)}
.dg-l.ok{fill:var(--dg-ok)}.dg-l.bad{fill:var(--dg-bad)}.dg-l.warn{fill:var(--dg-warn)}.dg-l.accent{fill:var(--dg-accent)}
.dg-tone-ok{fill:var(--dg-ok)}.dg-tone-bad{fill:var(--dg-bad)}.dg-tone-warn{fill:var(--dg-warn)}.dg-tone-accent{fill:var(--dg-accent)}
.m{font-family:var(--dg-mono)}
.dg-halo{stroke:var(--dg-bg);stroke-width:5px;paint-order:stroke;stroke-linejoin:round}
.dg-halo.on-region{stroke:var(--dg-region)}
.dg-e{fill:none;stroke:var(--dg-ink2);stroke-width:1.4;stroke-linecap:round;stroke-linejoin:round}
.dg-e.data{stroke:var(--dg-accent)}
.dg-e.ok{stroke:var(--dg-ok)}
.dg-e.deny{stroke:var(--dg-bad);stroke-dasharray:5 3.5}
.dg-e.warn{stroke:var(--dg-warn)}
.dg-e.rec{stroke:var(--dg-ink3);stroke-width:1.1;stroke-dasharray:1.5 3.5}
.dg-e.reply{stroke-dasharray:4.5 3.5;stroke-width:1.2}
.dg-e.thin{stroke-width:1.1;stroke:var(--dg-ink3)}
.dg-ah{fill:var(--dg-ink2)}.dg-ah.data{fill:var(--dg-accent)}.dg-ah.ok{fill:var(--dg-ok)}.dg-ah.deny{fill:var(--dg-bad)}.dg-ah.warn{fill:var(--dg-warn)}.dg-ah.rec{fill:var(--dg-ink3)}
.dg-life{stroke:var(--dg-line);stroke-width:1.25;stroke-dasharray:3 4;fill:none}
.dg-act{fill:var(--dg-surface);stroke:var(--dg-stroke);stroke-width:1.1}
.dg-act.core{fill:var(--dg-accent-tint);stroke:var(--dg-accent)}
.dg-frame{fill:none;stroke:var(--dg-ink3);stroke-width:1;stroke-dasharray:none}
.dg-frame-tag{fill:var(--dg-region);stroke:var(--dg-ink3);stroke-width:1}
.dg-div{stroke:var(--dg-ink3);stroke-width:1;stroke-dasharray:4 3}
.dg-badge{fill:var(--dg-ink);stroke:none}
.dg-badge-t{fill:var(--dg-bg);font-size:10.5px;font-weight:700}
.dg-pill{fill:var(--dg-region);stroke:var(--dg-line);stroke-width:1}
.dg-dot{fill:var(--dg-ink2)}
""".strip()


def docs_css():
    light_palette = {k: v for k, v in LIGHT.items() if k != "bg"}
    dark_palette = {k: v for k, v in DARK.items() if k != "bg"}
    light = variables(light_palette, ".dg")
    dark = variables(dark_palette, ':root[data-theme="dark"] .dg')
    dark_shell = variables(dark_palette, 'html:not([data-theme="light"]) #documentation .dg')
    dark_auto = variables(dark_palette, ':root:not([data-theme="light"]) .dg')
    dark_home = variables(dark_palette, 'html:not([data-theme="light"]) #project-home .dg')
    scoped = "\n".join(
        ",".join(f".dg {part.strip()}" for part in selector.split(",")) + "{" + body + "}"
        for selector, body in re.findall(r"([^{}]+)\{([^{}]*)\}", RULES)
    )
    return (
        f"{light}\n"
        f"@media (prefers-color-scheme: dark){{{dark_auto}}}\n"
        f"{dark}\n{dark_shell}\n{dark_home}\n"
        f".dg{{--dg-bg:var(--bg);--dg-fade:rgba(120,120,120,.26);--dg-mono:var(--font-mono);margin:18px 0 var(--block-gap,18px);padding:0}}\n"
        f".dg-scroll{{overflow-x:auto;overflow-y:hidden;border:1px solid var(--line);border-radius:var(--radius,8px);"
        f"background-color:var(--bg);-webkit-overflow-scrolling:touch;overscroll-behavior-x:contain;"
        f"background-image:linear-gradient(to right,var(--bg) 30%,transparent),linear-gradient(to left,var(--bg) 30%,transparent),"
        f"linear-gradient(to right,var(--dg-fade),transparent),linear-gradient(to left,var(--dg-fade),transparent);"
        f"background-position:0 0,100% 0,0 0,100% 0;background-repeat:no-repeat;background-size:36px 100%,36px 100%,12px 100%,12px 100%;"
        f"background-attachment:local,local,scroll,scroll}}\n"
        f".dg-scroll:focus-visible{{outline:2px solid var(--focus);outline-offset:2px}}\n"
        f".dg svg{{display:block;width:100%;height:auto;margin:0 auto;font-family:var(--font-body)}}\n"
        f".dg figcaption{{margin-top:8px;color:var(--muted);font-size:12.5px;line-height:1.45}}\n"
        f"@media (max-width:760px){{.dg-scroll{{background-size:36px 100%,36px 100%,20px 100%,20px 100%;--dg-fade:rgba(120,120,120,.45)}}"
        f".dg figcaption::before{{content:\"\\21C6  \";font-family:var(--font-mono)}}}}\n"
        f"{scoped}"
    )


def standalone_css(palette):
    root = variables({**palette}, "svg") + f"svg{{--dg-mono:{FONT_MONO};font-family:{FONT_SANS}}}"
    return root + "\n" + RULES
