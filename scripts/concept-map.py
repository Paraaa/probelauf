"""Draw the concept map on the overview page, an inline SVG that follows the site's theme.

The figure is one line of SVG inside ``<figure class="concept-map">`` in
``docs/concepts/01-overview.md``. Change the layout here, not in the page, then run the script.

Usage: ``python scripts/concept-map.py [--preview FILE]``. Without options it rewrites the
figure in the page. With ``--preview`` it writes a standalone SVG with fixed light colours
instead, e.g. for ``rsvg-convert``.
"""

import argparse
import re
from pathlib import Path

PAGE = Path(__file__).resolve().parents[1] / "docs" / "concepts" / "01-overview.md"
"""The page that holds the figure."""

THEME = {
    "fg": "currentColor",
    "muted": "var(--vp-c-text-2)",
    "brand": "var(--vp-c-brand-1)",
    "bg": "var(--vp-c-bg)",
    "soft": "var(--vp-c-bg-soft)",
    "font": "var(--vp-font-family-base, sans-serif)",
}
"""Colours for the page: CSS variables of the VitePress theme."""

PREVIEW = {
    "fg": "#172033",
    "muted": "#5b6577",
    "brand": "#b83e14",
    "bg": "#ffffff",
    "soft": "#f6f6f7",
    "font": "sans-serif",
}
"""Fixed light colours for a standalone preview."""

W, H = 1000, 625
LX, LW = 30, 170
AX, AW = 280, 170
BX, BW = 520, 160
CX, CW = 750, 200
MY, MH = 300, 64
R1, R2, RH = 440, 548, 60

LABEL = (
    "How Probelauf fits together. Your agent calls your tools on an MCP server, which read "
    "and write your system. Probelauf seeds the system from a scenario, sends the scenario's "
    "message to the agent, records the transcript and snapshots the end state, and checks both "
    "in code. Scenarios are drafted from production traces by Claude Code and approved by you; "
    "the expected end state comes from running reference calls on your system. Results over k "
    "repeats are compared between configs, and an optimizer can propose a new agent config."
)
"""The figure's ``aria-label``: what it shows, for readers who can't see it."""


class Drawing:
    """Collect SVG elements in one colour scheme.

    Attributes:
        c (dict[str, str]): Colour and font values, :data:`THEME` or :data:`PREVIEW`.
        parts (list[str]): The elements drawn so far.
    """

    def __init__(self, colours: dict[str, str]) -> None:
        """Start an empty drawing.

        Args:
            colours (dict[str, str]): :data:`THEME` or :data:`PREVIEW`.
        """
        self.c = colours
        self.parts: list[str] = []

    def _style(self, **props: str) -> str:
        return ";".join(f"{k.replace('_', '-')}:{v}" for k, v in props.items())

    def box(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        title: str,
        subs: tuple[str, ...] = (),
        *,
        main: bool = False,
        accent: bool = False,
    ) -> None:
        """Draw a box with a title and lines below it.

        Args:
            x (float): Left edge.
            y (float): Top edge.
            w (float): Width.
            h (float): Height.
            title (str): Bold first line.
            subs (tuple[str, ...]): Smaller lines below the title.
            main (bool): Part of the agent's own path: brand outline, soft fill.
            accent (bool): Show the first of ``subs`` in the brand colour.
        """
        c = self.c
        stroke = c["brand"] if main else c["fg"]
        opacity = "1" if main else "0.45"
        self.parts.append(
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="8" '
            f'style="{self._style(fill=c["soft"] if main else c["bg"], stroke=stroke)}" '
            f'stroke-width="{2 if main else 1}" stroke-opacity="{opacity}"/>'
        )
        cx = x + w / 2
        ty = y + (h - 14 * len(subs)) / 2 + 5
        self.parts.append(
            f'<text x="{cx}" y="{ty:.0f}" text-anchor="middle" font-size="14" '
            f'font-weight="{700 if main else 600}" style="{self._style(fill=c["fg"])}">'
            f"{title}</text>"
        )
        for i, sub in enumerate(subs):
            colour = c["brand"] if accent and i == 0 else c["muted"]
            self.parts.append(
                f'<text x="{cx}" y="{ty + 16 + 14 * i:.0f}" text-anchor="middle" '
                f'font-size="11.5" style="{self._style(fill=colour)}">{sub}</text>'
            )

    def arrow(
        self,
        points: list[tuple[float, float]],
        label: str | None = None,
        at: tuple[float, float] = (0, 0),
        anchor: str = "middle",
        *,
        dashed: bool = False,
        both: bool = False,
    ) -> None:
        """Draw a polyline with an arrowhead and an optional label.

        Args:
            points (list[tuple[float, float]]): Corners, from the start to the head.
            label (str | None): Text near the line.
            at (tuple[float, float]): Where the label goes.
            anchor (str): The label's ``text-anchor``.
            dashed (bool): Draw a dashed line.
            both (bool): Put a head at the start, too.
        """
        d = " ".join(f"{'M' if i == 0 else 'L'}{x:g},{y:g}" for i, (x, y) in enumerate(points))
        extra = (' stroke-dasharray="5 4"' if dashed else "") + (
            ' marker-start="url(#pl-arrow)"' if both else ""
        )
        self.parts.append(
            f'<path d="{d}" fill="none" style="{self._style(stroke=self.c["fg"])}" '
            f'stroke-opacity="0.7" stroke-width="1.3"{extra} marker-end="url(#pl-arrow)"/>'
        )
        if label:
            self.parts.append(
                f'<text x="{at[0]:g}" y="{at[1]:g}" text-anchor="{anchor}" font-size="11.5" '
                f'style="{self._style(fill=self.c["muted"])}">{label}</text>'
            )

    def section(self, x: float, y: float, text: str) -> None:
        """Draw a section heading.

        Args:
            x (float): Left edge.
            y (float): Baseline.
            text (str): The heading.
        """
        self.parts.append(
            f'<text x="{x}" y="{y}" font-size="11" font-weight="700" letter-spacing="0.08em" '
            f'style="{self._style(fill=self.c["brand"])}">{text}</text>'
        )

    def svg(self, *, standalone: bool = False) -> str:
        """Return the drawing as one line of SVG.

        Args:
            standalone (bool): Add the namespace and a white background, for a file.

        Returns:
            str: The ``<svg>`` element.
        """
        c = self.c
        head = '<svg xmlns="http://www.w3.org/2000/svg" ' if standalone else "<svg "
        background = f'<rect width="{W}" height="{H}" fill="#fff"/>' if standalone else ""
        return (
            f'{head}viewBox="0 0 {W} {H}" role="img" aria-label="{LABEL}" '
            f'style="{self._style(font_family=c["font"])}">{background}'
            '<defs><marker id="pl-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" '
            'markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" '
            f'style="{self._style(fill=c["fg"])}" fill-opacity="0.7"/></marker></defs>'
            + "".join(self.parts)
            + "</svg>"
        )


def draw(colours: dict[str, str]) -> Drawing:
    """Draw the concept map.

    Args:
        colours (dict[str, str]): :data:`THEME` or :data:`PREVIEW`.

    Returns:
        Drawing: The finished drawing.
    """
    d = Drawing(colours)
    mid = LX + LW / 2

    d.section(LX, 26, "1 · CREATE SCENARIOS")
    d.box(LX, 38, LW, 50, "production traces", ("conversations with feedback",))
    d.box(LX, 120, LW, 60, "drafter", ("Claude Code", "proposes reference calls"), accent=True)
    d.box(LX, 214, LW, 50, "you review", ("approve, edit or reject",), accent=True)
    d.arrow([(mid, 88), (mid, 120)], "a turn to test", (mid + 8, 108), "start")
    d.arrow([(mid, 180), (mid, 214)], "draft + evidence", (mid + 8, 201), "start")
    d.arrow(
        [(LX + LW, 150), (985, 150), (985, MY + 22), (CX + CW, MY + 22)],
        "reference calls run on your system: the expected end state",
        (620, 142),
        dashed=True,
    )

    d.section(AX, MY - 52, "2 · RUN AN ATTEMPT")
    d.box(LX, MY, LW, MH, "scenario", ("fixtures · clock · message", "expected outcome"))
    d.arrow([(mid, 264), (mid, MY)], "approve", (mid - 8, 286), "end")
    d.box(AX, MY, AW, MH, "your agent", ("prompt + tool descriptions", "(agent config)"), main=True)
    d.box(BX, MY, BW, MH, "MCP server", ("your tools",), main=True)
    d.box(CX, MY, CW, MH, "your system", ("database · clock · outbox",), main=True)
    d.arrow(
        [(LX + LW - 20, MY), (LX + LW - 20, MY - 22), (CX + CW - 40, MY - 22), (CX + CW - 40, MY)],
        "reset · seed fixtures · freeze the clock",
        (CX - 10, MY - 28),
        "end",
    )
    d.arrow([(LX + LW, MY + 20), (AX, MY + 20)], "message", ((LX + LW + AX) / 2, MY + 13))
    gap = (AX + AW + BX) / 2
    d.arrow([(AX + AW, MY + 24), (BX, MY + 24)], "tool calls", (gap, MY + 17))
    d.arrow([(BX, MY + 44), (AX + AW, MY + 44)], "results", (gap, MY + 58))
    d.arrow(
        [(BX + BW, MY + 32), (CX, MY + 32)],
        "read · write",
        ((BX + BW + CX) / 2, MY + 25),
        both=True,
    )

    d.section(LX, R1 + 34, "3 · GRADE AND COMPARE")
    d.box(AX, R1, AW, RH, "transcript", ("reply · tool calls · steps",))
    d.box(BX, R1, BW, RH, "checks", ("plain code; facts read", "by Claude Code"))
    d.box(CX, R1, CW, RH, "end state", ("snapshot after the attempt",))
    d.arrow(
        [(AX + AW / 2, MY + MH), (AX + AW / 2, R1)], "records", (AX + AW / 2 + 8, R1 - 34), "start"
    )
    d.arrow(
        [(CX + CW / 2, MY + MH), (CX + CW / 2, R1)], "snapshot", (CX + CW / 2 + 8, R1 - 34), "start"
    )
    d.arrow([(AX + AW, R1 + RH / 2), (BX, R1 + RH / 2)])
    d.arrow([(CX, R1 + RH / 2), (BX + BW, R1 + RH / 2)])

    d.box(AX, R2, AW, RH, "optimizer", ("Claude Code", "proposes a new agent config"), accent=True)
    d.box(BX, R2, BW, RH, "result × k", ("pass · fail · error",))
    d.box(CX, R2, CW, RH, "compare two configs", ("broke · fixed · noise",))
    d.arrow([(BX + BW / 2, R1 + RH), (BX + BW / 2, R2)])
    d.arrow([(BX + BW, R2 + RH / 2), (CX, R2 + RH / 2)])
    d.arrow([(BX, R2 + RH / 2), (AX + AW, R2 + RH / 2)], "failed", (gap, R2 + RH / 2 - 7))
    d.arrow(
        [(AX, R2 + RH / 2), (AX - 30, R2 + RH / 2), (AX - 30, MY + 50), (AX, MY + 50)],
        "you adopt it",
        (AX - 38, R2 - 50),
        "end",
    )
    return d


def main() -> None:
    """Rewrite the figure in the page, or write a preview with ``--preview``."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preview", type=Path, help="write a standalone SVG here instead")
    args = parser.parse_args()
    if args.preview:
        args.preview.write_text(draw(PREVIEW).svg(standalone=True) + "\n")
        return
    page = PAGE.read_text()
    figure = re.compile(r'(<figure class="concept-map">\n)<svg[^\n]*</svg>\n')
    if not figure.search(page):
        raise SystemExit(f"no concept-map figure in {PAGE}")
    PAGE.write_text(figure.sub(lambda m: m.group(1) + draw(THEME).svg() + "\n", page, count=1))


if __name__ == "__main__":
    main()
