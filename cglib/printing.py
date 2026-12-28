"""Drawing a chessboard to print, in true size. All lengths are in millimetres."""

from __future__ import annotations

import math

A4 = (210.0, 297.0)
_PAPERS = {"A4": A4, "A3": (297.0, 420.0)}
# Height under the board for the text and the line to check with a ruler.
_FOOTER = 16.0
# Printers cannot print up to the edge of the paper.
_EDGE = 8.0


def paper(columns: int, rows: int, square: float) -> tuple[str | None, float, float]:
    """Name (None if no usual paper is large enough), width and height of the page."""
    width, height = _needed(columns, rows, square)
    for name, (short, long) in _PAPERS.items():
        for page in ((long, short), (short, long)):
            if width <= page[0] and height <= page[1]:
                return name, *page
    return None, width, height


def paper_note(columns: int, rows: int, square: float) -> str:
    """Which paper the board needs, and what to change when it does not fit A4."""
    name, page_width, page_height = paper(columns, rows, square)
    turn = "landscape" if page_width > page_height else "portrait"
    if name == "A4":
        return f"The board fits on A4 paper, {turn}."
    width, height = _needed(columns, rows, square)
    note = f"The board needs a page of {width:g} x {height:g} mm. It does not fit on A4 paper."
    if name:
        note += f" It fits on {name}, {turn}."
    # The same limits as _needed(), solved for the square size.
    largest = max(
        min(across / (columns + 3), (down - _FOOTER) / (rows + 3))
        for across, down in (A4, A4[::-1])
    )
    if largest >= 1:
        note += f" For A4, use squares of {math.floor(largest)} mm or less."
    return note


def svg(columns: int, rows: int, square: float) -> str:
    """The board with a white margin of one square or more, and a line of known length."""
    _, page_width, page_height = paper(columns, rows, square)
    left = (page_width - (columns + 1) * square) / 2
    top = (page_height - _FOOTER - (rows + 1) * square) / 2
    squares = "\n".join(
        f'<rect x="{left + x * square:.4f}" y="{top + y * square:.4f}" '
        f'width="{square:.4f}" height="{square:.4f}"/>'
        for y in range(rows + 1)
        for x in range(columns + 1)
        if (x + y) % 2 == 0
    )
    ruler = 100 if page_width >= 100 + 2 * _EDGE else 10
    line = page_height - _EDGE
    text = (
        f"{columns} x {rows} inner corners, squares of {square:g} mm. "
        f"Print at 100% (actual size). The line below must be {ruler} mm long."
    )
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="{page_width:g}mm" height="{page_height:g}mm" \
viewBox="0 0 {page_width:g} {page_height:g}">
<style>@page {{ size: {page_width:g}mm {page_height:g}mm; margin: 0 }}</style>
<path fill="#fff" d="M0 0H{page_width:g}V{page_height:g}H0Z"/>
<g fill="#000">
{squares}
</g>
<path fill="none" stroke="#000" stroke-width="0.3" \
d="M{_EDGE:g} {line - 1.5:g}v3m0 -1.5h{ruler}m0 -1.5v3"/>
<text x="{_EDGE:g}" y="{line - 3.5:g}" font-family="Arial, Helvetica, sans-serif" \
font-size="3.5">{text}</text>
</svg>
"""


def _needed(columns: int, rows: int, square: float) -> tuple[float, float]:
    return (columns + 3) * square, (rows + 3) * square + _FOOTER
