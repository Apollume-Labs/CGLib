"""The board to print: true size, and found again by Chessboard.detect."""

import re

import numpy as np
import pytest

from cglib import Chessboard
from cglib.cli import main

DOTS = 5  # per mm


def draw(svg):
    """Draw the squares of the file. The other marks are far from the board."""
    width, height = map(float, re.search(r'width="([\d.]+)mm" height="([\d.]+)mm"', svg).groups())
    assert f'viewBox="0 0 {width:g} {height:g}"' in svg  # one unit is one mm
    image = np.full((round(height * DOTS), round(width * DOTS)), 255, np.uint8)
    squares = np.array(
        re.findall(r'<rect x="([\d.]+)" y="([\d.]+)" width="([\d.]+)" height="([\d.]+)"', svg),
        dtype=float,
    )
    for x, y, w, h in np.rint(squares * DOTS).astype(int):
        image[y : y + h, x : x + w] = 0
    return image, squares


@pytest.mark.parametrize("size", [(9, 6, 20), (6, 9, 20), (4, 3, 12.5), (9, 6, 25), (12, 9, 60)])
def test_printed_board_is_found_and_has_the_true_size(size):
    board = Chessboard(*size)
    image, squares = draw(board.to_svg())
    corners = board.detect(image)
    assert corners is not None
    step = np.linalg.norm(corners[1] - corners[0]) / DOTS
    assert step == pytest.approx(board.square_size, abs=0.1)
    # White margin of one square on each side.
    page = np.array(image.shape[::-1]) / DOTS
    assert (squares[:, :2] >= board.square_size - 0.01).all()
    assert (squares[:, :2] + squares[:, 2:] <= page - board.square_size + 0.01).all()


def test_file_has_a_line_to_check_with_a_ruler(tmp_path):
    Chessboard(9, 6, 20).save_svg(tmp_path / "board.svg")
    svg = (tmp_path / "board.svg").read_text(encoding="utf-8")
    assert "Print at 100%" in svg
    assert "must be 100 mm long" in svg
    assert "h100" in svg
    assert 'width="297mm" height="210mm"' in svg


def test_paper():
    assert Chessboard(9, 6, 20).paper == "The board fits on A4 paper, landscape."
    assert Chessboard(6, 9, 20).paper == "The board fits on A4 paper, portrait."
    assert Chessboard(9, 6, 25).paper == (
        "The board needs a page of 300 x 241 mm. It does not fit on A4 paper. "
        "It fits on A3, landscape. For A4, use squares of 21 mm or less."
    )
    assert "A3" not in Chessboard(9, 6, 60).paper
    # The advice is right: that size fits, and the next one does not.
    assert "fits on A4" in Chessboard(9, 6, 21).paper
    assert "not fit" in Chessboard(9, 6, 22).paper
    assert "use squares" not in Chessboard(300, 300, 5).paper


def test_board_command(tmp_path, capsys):
    target = tmp_path / "board.svg"
    options = ["--columns", "9", "--rows", "6", "-o", str(target)]
    assert main(["board", "--square", "25", *options]) == 0
    assert "does not fit on A4" in capsys.readouterr().out
    assert target.read_text(encoding="utf-8").startswith("<?xml")
    assert main(["board", "--square", "0", *options]) == 1
