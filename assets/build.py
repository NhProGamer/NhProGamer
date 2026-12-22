# /// script
# dependencies = ["fonttools[woff]", "brotli", "pillow"]
# ///
"""Builds the profile README pictures in the nhsoul.fr theme (Manchette).

Run: uv run assets/build.py   (reads fonts, photo and dither masks from ../nhsoul)

Every picture is a self-contained SVG: subset fonts and the photo are
inlined, colours come from the site tokens, motion uses stepped SMIL so it
plays inside GitHub's <img> and keeps the site's 1-bit look.
"""
import base64, io, math
from pathlib import Path
from fontTools.ttLib import TTFont
from fontTools import subset
from PIL import Image

HERE = Path(__file__).parent
SITE = Path.home() / "Git/nhsoul"
FONTS = SITE / "themes/manchette/static/fonts"
DITHER = SITE / "themes/manchette/assets/dither"
PHOTO = SITE / "assets/images/pfp-min.jpg"
HUE = 292


# ---- colours: the site's oklch tokens, converted to sRGB hex ----
def oklch(l, c, h=HUE):
    a, b = c * math.cos(math.radians(h)), c * math.sin(math.radians(h))
    l_ = l + 0.3963377774 * a + 0.2158037573 * b
    m_ = l - 0.1055613458 * a - 0.0638541728 * b
    s_ = l - 0.0894841775 * a - 1.2914855480 * b
    L, M, S = l_ ** 3, m_ ** 3, s_ ** 3
    rgb = (4.0767416621 * L - 3.3077115913 * M + 0.2309699292 * S,
           -1.2684380046 * L + 2.6097574011 * M - 0.3413193965 * S,
           -0.0041960863 * L - 0.7034186147 * M + 1.7076147010 * S)
    def enc(x):
        x = min(max(x, 0), 1)
        return round(255 * (12.92 * x if x <= 0.0031308 else 1.055 * x ** (1 / 2.4) - 0.055))
    return "#%02x%02x%02x" % tuple(enc(x) for x in rgb)

THEMES = {
    "light": dict(paper=oklch(.975, .007), ink=oklch(.19, .022), ink2=oklch(.34, .02), muted=oklch(.47, .02),
                  accent=oklch(.48, .2), halo=oklch(.83, .07)),
    "dark": dict(paper=oklch(.16, .014), ink=oklch(.94, .01), ink2=oklch(.84, .014), muted=oklch(.72, .018),
                 accent=oklch(.74, .14), halo=oklch(.33, .06)),
}
BAND = dict(bg=oklch(.19, .03), ink=oklch(.96, .008), muted=oklch(.78, .02), focus=oklch(.80, .13))


# ---- fonts: subset to the characters used, inline as woff2 ----
class Face:
    def __init__(self, file, family):
        self.path, self.family = FONTS / file, family
        self.font = TTFont(self.path)
        self.cmap, self.hmtx = self.font.getBestCmap(), self.font["hmtx"]
        self.upm = self.font["head"].unitsPerEm
        self.chars = set()

    def width(self, text, size):
        self.chars |= set(text)
        return sum(self.hmtx[self.cmap[ord(ch)]][0] for ch in text) * size / self.upm

    def css(self):
        opts = subset.Options(); opts.flavor = "woff2"; opts.layout_features = []
        f = TTFont(self.path)
        s = subset.Subsetter(opts); s.populate(text="".join(sorted(self.chars))); s.subset(f)
        buf = io.BytesIO(); f.flavor = "woff2"; f.save(buf)
        return "@font-face{font-family:'%s';src:url(data:font/woff2;base64,%s)}" % (self.family, base64.b64encode(buf.getvalue()).decode())

def faces():
    return dict(bold=Face("ApfelGrotezk-Fett.woff2", "AG Bold"), reg=Face("ApfelGrotezk-Regular.woff2", "AG"),
                body=Face("Inter-latin.woff2", "Inter"), mono=Face("DepartureMono-Regular.woff2", "Departure"))


def png_uri(path):
    return "data:image/png;base64," + base64.b64encode(Path(path).read_bytes()).decode()

def photo_uri(size=192):
    im = Image.open(PHOTO).convert("RGB"); w, h = im.size; s = min(w, h)
    im = im.crop(((w - s) // 2, int((h - s) * .45), (w - s) // 2 + s, int((h - s) * .45) + s)).resize((size, size), Image.LANCZOS)
    buf = io.BytesIO(); im.save(buf, "JPEG", quality=86)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()

def pixel_circle(cx, cy, d, n=16):
    """The site's pixel circle: a disc rasterised on an n x n grid, as a polygon."""
    r, rows, pts = n / 2, [], []
    for y in range(n):
        yc = y + .5 - r; x0 = round(r - math.sqrt(max(r * r - yc * yc, 0))); rows.append((x0, n - x0))
    for y, (a, b) in enumerate(rows): pts += [(b, y), (b, y + 1)]
    for y, (a, b) in reversed(list(enumerate(rows))): pts += [(a, y + 1), (a, y)]
    k, ox, oy = d / n, cx - d / 2, cy - d / 2
    return " ".join("%g,%g" % (ox + x * k, oy + y * k) for x, y in pts)

def notched(x, y, w, h, t, u):
    """A notched 2px frame (the site's outline: four offset shadows, corners out)."""
    return (f'<path d="M{x+t} {y}h{w-2*t}v{t}h{t}v{h-2*t}h-{t}v{t}h-{w-2*t}v-{t}h-{t}v-{h-2*t}h{t}z'
            f'M{x+t} {y+u}v{t-u}h-{t-u}v{h-2*t}h{t-u}v{t-u}h{w-2*t}v-{t-u}h{t-u}v-{h-2*t}h-{t-u}v-{t-u}z" fill-rule="evenodd"/>')

CHECKER = '<pattern id="ck" width="4" height="4" patternUnits="userSpaceOnUse"><rect width="2" height="2" fill="#fff"/><rect x="2" y="2" width="2" height="2" fill="#fff"/></pattern>'

def draw_in(mid, x, y, w, h, begin, dur=.64, steps=8):
    """Mask that draws a box in from the top in steps, led by a band of dots:
    the site's wipe, as used on the hero letters and the index word."""
    band = 24
    ys = ";".join("%g" % (y - band + (h + band) * i / steps) for i in range(steps + 1))
    hs = ";".join("%g" % (max(0, (h + band) * i / steps - band)) for i in range(steps + 1))
    kt = ";".join("%g" % (i / steps) for i in range(steps + 1))
    a = f'begin="{begin}s" dur="{dur}s" calcMode="discrete" fill="freeze" keyTimes="{kt}"'
    return (f'<mask id="{mid}" maskUnits="userSpaceOnUse" x="{x}" y="{y - band}" width="{w}" height="{h + 2 * band}">'
            f'<rect x="{x}" y="{y}" width="{w}" height="0" fill="#fff"><animate attributeName="height" values="{hs}" {a}/></rect>'
            f'<rect x="{x}" y="{y - band}" width="{w}" height="{band}" fill="url(#ck)"><animate attributeName="y" values="{ys}" {a}/></rect></mask>')

def svg(w, h, body, f, title):
    css = "".join(x.css() for x in f.values() if x.chars)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" shape-rendering="crispEdges">'
            f'<title>{title}</title><style>{css}</style>{body}</svg>\n')


# ---- banner: the site hero ----
def banner(theme):
    t, f = THEMES[theme], faces()
    W, H = 1200, 470
    hello, name, lead1, lead2 = "Bonjour, je suis", "Néo Huyghe.", "Développeur backend en alternance chez Elosi,", "je fais tourner des logiciels en prod’ depuis 2024."
    x0, size = 64, 116
    defs, body = [CHECKER], []
    # halo: the dithered disc in the free corner
    body.append(f'<rect x="760" y="-40" width="440" height="440" fill="{t["halo"]}" mask="url(#halo)" opacity="0">'
                f'<animate attributeName="opacity" values="0;.34;.67;1" keyTimes="0;.33;.66;1" calcMode="discrete" begin="1s" dur=".6s" fill="freeze"/></rect>')
    defs.append(f'<mask id="halo" maskUnits="userSpaceOnUse" x="760" y="-40" width="440" height="440"><image href="{png_uri(DITHER / "halo.png")}" x="760" y="-40" width="440" height="440" style="image-rendering:pixelated"/></mask>')
    # greeting
    hw = f["reg"].width(hello, 56)
    defs.append(draw_in("m-hello", x0, 70, hw + 8, 70, .1))
    body.append(f'<text x="{x0}" y="122" font-family="AG" font-size="56" fill="{t["ink2"]}" letter-spacing="-.8" mask="url(#m-hello)">{hello}</text>')
    # photo in a pixel circle, grown in steps
    cx, cy, d = x0 + 46, 220, 92
    defs.append(f'<clipPath id="pc"><polygon points="{pixel_circle(cx, cy, d)}"/></clipPath>')
    body.append(f'<g transform="translate({cx} {cy})"><g><animateTransform attributeName="transform" type="scale" values=".25;.5;.75;1" keyTimes="0;.25;.5;.75" calcMode="discrete" begin=".35s" dur=".48s" fill="freeze"/>'
                f'<g transform="translate({-cx} {-cy})"><image href="{photo_uri()}" x="{cx - d/2}" y="{cy - d/2}" width="{d}" height="{d}" clip-path="url(#pc)"/></g></g></g>')
    # the name, one letter at a time, as the hero does
    x = cx + d / 2 + 26
    for k, ch in enumerate(name):
        cw = f["bold"].width(ch, size)
        if ch != " ":
            defs.append(draw_in(f"m{k}", x - 4, 150, cw + 10, 150, .5 + k * .07))
            body.append(f'<text x="{x:.1f}" y="258" font-family="AG Bold" font-size="{size}" fill="{t["ink"]}" mask="url(#m{k})">{ch}</text>')
        x += cw - 1.7
    # lead, stepping in
    step = '<animate attributeName="opacity" values="0;.5;1" keyTimes="0;.5;1" calcMode="discrete" begin="1.4s" dur=".36s" fill="freeze"/>'
    f["body"].width(lead1 + lead2, 27)
    body.append(f'<g font-family="Inter" font-size="27" fill="{t["ink"]}" opacity="0">{step}<text x="{x0}" y="338">{lead1}</text><text x="{x0}" y="376">{lead2}</text></g>')
    # the 4px rule that frays into dots
    body.append(f'<rect x="0" y="422" width="{W}" height="4" fill="{t["ink"]}"/>')
    defs.append(f'<pattern id="fd" width="32" height="40" patternUnits="userSpaceOnUse" x="0" y="426"><image href="{png_uri(DITHER / "fade-down.png")}" width="32" height="40" style="image-rendering:pixelated"/></pattern>'
                f'<mask id="fray" maskUnits="userSpaceOnUse" x="0" y="426" width="{W}" height="40"><rect x="0" y="426" width="{W}" height="40" fill="url(#fd)"/></mask>')
    body.append(f'<rect x="0" y="426" width="{W}" height="40" fill="{t["ink"]}" mask="url(#fray)"/>')
    bg = f'<rect width="{W}" height="{H}" fill="{t["paper"]}"/>'
    return svg(W, H, f'<defs>{"".join(defs)}</defs>{bg}{"".join(body)}', f, "Bonjour, je suis Néo Huyghe. Développeur backend en alternance chez Elosi.")


# ---- the AI band: statement and commit trailer ----
def band():
    f, b = faces(), BAND
    W, H = 1200, 540
    defs, body = [CHECKER], []
    body.append(f'<rect width="{W}" height="{H}" fill="{b["bg"]}"/>')
    lines = ["Le code peut venir d’une IA.", "La responsabilité, non."]
    for i, line in enumerate(lines):
        lw = f["bold"].width(line, 76)
        defs.append(draw_in(f"s{i}", 60, 74 + i * 84, lw + 12, 104, .3 + i * .42, .72, 9))
        body.append(f'<text x="64" y="{150 + i * 84}" font-family="AG Bold" font-size="76" letter-spacing="-1.2" fill="{b["ink"]}" mask="url(#s{i})">{line}</text>')
    # trailer box: notched 2px frame, pixel mono at 22px
    rows = [("Co-authored-by:", None), ("Reviewed-by:", "Néo Huyghe"), ("Tested-by:", "Néo Huyghe"), ("Deployed-by:", "Néo Huyghe"), ("Maintained-by:", "Néo Huyghe")]
    cyc = ["Claude", "GPT", "Gemini", "Mistral"]
    adv = f["mono"].width("M", 22)
    for k, v in rows: f["mono"].width(k + (v or "") + "".join(cyc), 22)
    bx, by, lh, pad = 66, 270, 36, 26
    vx = bx + pad + adv * 17
    bw, bh = int(pad * 2 + adv * 27), pad * 2 + lh * len(rows) - 8
    body.append(f'<g fill="{b["focus"]}">{notched(bx - 2, by - 2, bw + 4, bh + 4, 2, 2)}</g>')
    for i, (k, v) in enumerate(rows):
        y = by + pad + 18 + i * lh
        body.append(f'<text x="{bx + pad}" y="{y}" font-family="Departure" font-size="22" fill="{b["focus"]}">{k}</text>')
        if v:
            body.append(f'<text x="{vx:.1f}" y="{y}" font-family="Departure" font-size="22" fill="{b["ink"]}">{v}</text>')
    # Co-authored-by cycles through the models, each with its block caret
    y0, n, slot = by + pad + 18, len(cyc), 2.4
    for j, v in enumerate(cyc):
        kt = f"0;{j/n:.4f};{(j+1)/n:.4f};1"
        vals = "0;1;0;0" if j else "1;0;0;1"
        if j == 0: kt, vals = f"0;{1/n:.4f};1", "1;0;0"
        body.append(f'<g opacity="{1 if j == 0 else 0}"><animate attributeName="opacity" values="{vals}" keyTimes="{kt}" calcMode="discrete" dur="{slot*n}s" repeatCount="indefinite"/>'
                    f'<text x="{vx:.1f}" y="{y0}" font-family="Departure" font-size="22" fill="{b["focus"]}">{v}</text>'
                    f'<rect x="{vx + adv * len(v) + 2:.1f}" y="{y0 - 18}" width="{adv:.1f}" height="22" fill="{b["focus"]}"><animate attributeName="opacity" values="1;0" dur="1s" calcMode="discrete" repeatCount="indefinite"/></rect></g>')
    return svg(W, H, f'<defs>{"".join(defs)}</defs>{"".join(body)}', f, "Le code peut venir d’une IA. La responsabilité, non. Co-authored-by: Claude, GPT, Gemini, Mistral. Reviewed, tested, deployed and maintained by Néo Huyghe.")


# ---- the footer dialog box ----
def dialog(theme):
    t, f = THEMES[theme], faces()
    W, H = 1200, 330
    x, y, w, h = 12, 12, 1160, 290
    defs, body = [CHECKER], []
    defs.append(f'<mask id="sh" maskUnits="userSpaceOnUse" x="0" y="0" width="{W}" height="{H}"><rect x="{x+8}" y="{y+8}" width="{w}" height="{h}" fill="url(#ck)"/></mask>')
    body.append(f'<rect x="{x+8}" y="{y+8}" width="{w}" height="{h}" fill="{t["accent"]}" mask="url(#sh)"/>')
    body.append(f'<rect x="{x+4}" y="{y+4}" width="{w-8}" height="{h-8}" fill="{t["paper"]}"/>')
    body.append(f'<g fill="{t["ink"]}">{notched(x, y, w, h, 4, 4)}<path d="M{x+10} {y+10}h{w-20}v{h-20}h-{w-20}z M{x+12} {y+12}v{h-24}h{w-24}v-{h-24}z" fill-rule="evenodd"/></g>')
    l1, l2, mail = "Un logiciel à faire tourner ?", "Écrivez-moi.", "contact@nhsoul.fr"
    for s in (l1, l2): f["bold"].width(s, 64)
    mw = f["body"].width(mail, 30)
    body.append(f'<g font-family="AG Bold" font-size="64" letter-spacing="-1" fill="{t["ink"]}"><text x="56" y="108">{l1}</text><text x="56" y="178">{l2}</text></g>')
    body.append(f'<text x="56" y="248" font-family="Inter" font-size="30" font-weight="600" fill="{t["ink"]}">{mail}</text><rect x="56" y="256" width="{mw:.0f}" height="2" fill="{t["muted"]}"/>')
    # the arrow that waits for a key press
    ax, ay, p = x + w - 64, y + h - 46, 4
    tri = "".join(f'<rect x="{ax + i*p}" y="{ay + r*p}" width="{p*(5-2*i)}" height="{p}"/>' for r, i in ((0, 0), (1, 1), (2, 2)))
    body.append(f'<g fill="{t["accent"]}"><animate attributeName="opacity" values="1;0" dur="1s" calcMode="discrete" repeatCount="indefinite"/>{tri}</g>')
    return svg(W, H, f'<defs>{"".join(defs)}</defs>{"".join(body)}', f, "Un logiciel à faire tourner ? Écrivez-moi : contact@nhsoul.fr")


# ---- the thick rule that frays, between sections ----
def rule(theme):
    t, f = THEMES[theme], faces()
    W = 1200
    defs = (f'<pattern id="fd" width="32" height="40" patternUnits="userSpaceOnUse" y="4"><image href="{png_uri(DITHER / "fade-down.png")}" width="32" height="40" style="image-rendering:pixelated"/></pattern>'
            f'<mask id="fray" maskUnits="userSpaceOnUse" x="0" y="4" width="{W}" height="40"><rect y="4" width="{W}" height="40" fill="url(#fd)"/></mask>')
    body = f'<rect width="{W}" height="4" fill="{t["ink"]}"/><rect y="4" width="{W}" height="40" fill="{t["ink"]}" mask="url(#fray)"/>'
    return svg(W, 44, f"<defs>{defs}</defs>{body}", f, "")


if __name__ == "__main__":
    out = HERE
    for th in THEMES:
        (out / f"banner-{th}.svg").write_text(banner(th))
        (out / f"dialog-{th}.svg").write_text(dialog(th))
        (out / f"rule-{th}.svg").write_text(rule(th))
    (out / "band.svg").write_text(band())
    for p in sorted(out.glob("*.svg")):
        print(f"{p.name:22} {p.stat().st_size // 1024} KB")
