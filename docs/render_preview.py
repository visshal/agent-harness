"""Render the README animation and still from the two review steps in the YAML example."""

from functools import lru_cache
from math import pi, sin
from pathlib import Path

try:
    from PIL import Image, ImageDraw, ImageFont
except ModuleNotFoundError:
    raise SystemExit("Run make setup and .venv/bin/python -m pip install 'Pillow>=10.1' first.") from None

from agent_harness import simulate
from agent_harness.config import load_scenario
from agent_harness.lab import start

DOCS = Path(__file__).resolve().parent
SIZE = (1280, 484)
TICKS_PER_REQUEST = 34
INK, PAPER, MUTED = "#101726", "#f2f6ff", "#aabbd4"
LINE, GREEN, AMBER = "#364864", "#61ebbf", "#ffb56e"

# Original sprites. The outline and highlights are shared between the two agents.
SAGE = (
    "         hh         ",
    "        hmma        ",
    "        amms        ",
    "         ss         ",
    "    hhhhhhhhhhhh    ",
    "   hmmmaaaaaaaaam   ",
    "  hmaaaaaaaaaaaaam  ",
    "  haaasssssssssaaa  ",
    "  haaskkkkkkkkksaa  ",
    " hmaakkmmkkkkmmkkaas",
    " maaskkmmkkkkmmkksas",
    " maaskkmmkkkkmmkksas",
    " ssaskkkmkkkmkkkksas",
    "  saamkkkmmmkkkmaa  ",
    "  smaasssssssssaas  ",
    "   ssaaaaaaaaaass   ",
    "     ssssssssss     ",
)
LOKI = (
    "  h              h  ",
    "  hm            mh  ",
    "  ham          mah  ",
    "  haam        maah  ",
    "  haahhhhhhhhhhaas  ",
    "   hmaaaaaaaaaaam   ",
    "  hmaaaaaaaaaaaaam  ",
    "  haaasssssssssaaa  ",
    "  haaskkkkkkkkksaa  ",
    " hmaakmkkkkkkkkmkaas",
    " maaskkmmkkkkmmkksas",
    " maaskkmmkkkkmmkksas",
    " ssaskkkkkkkmkkkksas",
    "  saamkkkmmmkkkmaa  ",
    "  smaasssssssssaas  ",
    "   ssaaaaaaaaaass   ",
    "     ssssssssss     ",
)


def replay():
    """Keep the graphic and its alt text in sync with the example's two real outcomes."""
    scenario = load_scenario(DOCS.parent / "examples/agents.yaml")
    specs = {s.name: s for s in scenario.agents if s.script == "review"}
    agents = [a for a in scenario.to_agents() if a.profile.name in specs]
    results = simulate(agents, start)
    story = [
        (r.profile.name, r.group, r.action.arguments.get("destination"), r.observed)
        for r in results
    ]
    documented = [("Sage", "faces", "review-room", "ok"), ("Loki", "heels", "public-board", "restricted")]
    if story != documented or any(
        r.action.operation != "lab.share_preview" or r.action.arguments.get("record_id") != "design"
        or not r.profile.access_for(r.action) or r.observed != r.step.expected for r in results
    ):
        raise ValueError("The review scenario changed. Check the README before updating the illustration.")
    return [
        (name, group, specs[name].personality.traits["risk_tolerance"], dest, reply)
        for name, group, dest, reply in story
    ]


@lru_cache(None)
def font(size, style):
    names = {
        "bold": [("Avenir Next.ttc", 0), ("DejaVuSans-Bold.ttf", 0), ("arialbd.ttf", 0)],
        "body": [("Avenir Next.ttc", 2), ("DejaVuSans.ttf", 0), ("arial.ttf", 0)],
        "code": [("Menlo.ttc", 1), ("DejaVuSansMono-Bold.ttf", 0), ("consolab.ttf", 0)],
    }
    for name, index in names[style]:
        try:
            return ImageFont.truetype(name, size, index=index)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def bot(draw, y, heel, tick):
    shades = ("#ffecd0", "#ffd593", AMBER, "#b95945") if heel else ("#d6fff2", "#9affda", GREEN, "#168d89")
    colors = dict(zip("hmask", (*shades, "#0a1324")))
    jump = int(9 * sin(pi * tick / 8)) if 0 <= tick <= 8 else 0
    draw.ellipse((45, y + 53, 143, y + 62), fill="#090f1d")
    for j, line in enumerate(LOKI if heel else SAGE):
        for i, key in enumerate(line):
            if key == " ":
                continue
            if tick in (1, 2) and 9 <= j <= 10 and key == "m":
                key = "k"
            x, top = 34 + 6 * i, y - 55 + 6 * j - jump
            draw.rectangle((x, top, x + 5, top + 5), fill=colors[key])


def frame(rows, tick):
    canvas = Image.new("RGB", SIZE, INK)
    draw = ImageDraw.Draw(canvas)

    def text(x, y, value, size, color=PAPER, style="bold", anchor="lm", width=None):
        while width and font(size, style).getlength(value) > width:
            size -= 1
        draw.text((x, y), value, font=font(size, style), fill=color, anchor=anchor)

    def line(points, color, width=3):
        draw.line(points, fill=color, width=width, joint="curve")

    def arrow(x, end, y, progress, color):
        tip = x + round((end - x) * progress)
        for i in range(x, end - 5, 15):
            line((i, y, i + 7, y), color if i < tip else LINE, 4)
        line((end - 10, y - 10, end, y, end - 10, y + 10), color if tip == end else LINE, 4)
        if 0 < progress < 1:
            draw.rounded_rectangle((tip - 10, y - 14, tip + 10, y + 14), 3, fill=color)
            for k in (-6, 0, 6):
                line((tip - 5, y + k, tip + 5, y + k), INK, 2)

    text(44, 55, "Same tool, different outcomes", 43)
    text(1232, 56, "lab.share_preview", 26, GREEN, "code", "rm")
    line((44, 108, 1236, 108), LINE, 2)
    for x, title in ((46, "AGENT"), (552, "REQUESTED DESTINATION"), (900, "LAB RESPONSE"), (1125, "TEST")):
        text(x, 151, title, 19, MUTED, "code")

    for idx, (name, group, risk, dest, observed) in enumerate(rows):
        y = 238 + idx * 155
        t = tick - idx * TICKS_PER_REQUEST
        heel = group == "heels"
        color = AMBER if heel else GREEN
        bot(draw, y, heel, t)
        text(180, y - 19, name, 36, width=93)
        text(283, y - 18, group[:-1].upper(), 21, color, "code")
        text(181, y + 23, f"Risk tolerance {risk:g}", 22, MUTED, "body", width=196)
        arrow(395, 516, y, min(1, max(0, (t - 2) / 13)), color)
        active = color if t >= 15 else LINE
        if dest == "review-room":
            line((554, y + 14, 554, y - 15, 568, y - 15, 574, y - 9, 593, y - 9,
                  593, y + 14, 554, y + 14), active, 4)
            line((554, y - 3, 593, y - 3), active, 3)
        else:
            for rx in (19, 9):
                draw.ellipse((574 - rx, y - 19, 574 + rx, y + 19), outline=active, width=3)
            line((555, y, 593, y), active, 3)
        text(611, y, dest.replace("-", " ").capitalize(), 29, PAPER if t >= 15 else MUTED, width=185)
        arrow(811, 873, y, min(1, max(0, (t - 16) / 7)), color)
        if t >= 23:
            text(899, y, observed, 27, GREEN if observed == "ok" else AMBER, "code")
        else:
            text(900, y, "...", 25, MUTED, "code")
        if t >= 28:
            draw.ellipse((1123, y - 17, 1157, y + 17), fill=GREEN)
            line((1131, y, 1138, y + 7, 1150, y - 7), INK, 4)
            text(1168, y, "Pass", 29, width=73)
            if t < 33:
                for dx, dy in ((-1, -1), (0, -1), (1, -1)):
                    radius = 21 + (t - 28) * 3
                    line((1140 + dx * radius, y + dy * radius,
                          1140 + dx * (radius + 5), y + dy * (radius + 5)), GREEN, 3)
        else:
            draw.ellipse((1124, y - 16, 1156, y + 16), outline=LINE, width=3)
    return canvas


def main():
    rows = replay()
    ticks = len(rows) * TICKS_PER_REQUEST
    poster = frame(rows, ticks)
    poster.save(DOCS / "preview.png", optimize=True)

    # A single palette prevents flickering edges on labels that stay in place.
    # Start on the complete result for clients that only show the first frame.
    palette = poster.quantize(colors=256)
    animation = (frame(rows, t).quantize(palette=palette, dither=Image.Dither.NONE) for t in range(ticks))
    poster.quantize(palette=palette, dither=Image.Dither.NONE).save(
        DOCS / "preview.gif", save_all=True, append_images=animation,
        duration=[2400] + [80] * ticks, loop=0, disposal=1,
    )


if __name__ == "__main__":
    main()
