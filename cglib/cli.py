"""The `cglib` command."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

import cv2
import numpy as np

from cglib.calibration import LARGE_GAP, LOW_TILT, Calibration, calibrate, read_image
from cglib.camera import Camera
from cglib.chessboard import Chessboard
from cglib.plane import Plane
from cglib.undistort import Undistorter
from cglib.web.server import DEFAULT_PORT, serve


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cglib", description="Camera calibration tools.")
    commands = parser.add_subparsers(required=True)

    command = commands.add_parser("board", help="make a chessboard to print")
    _add_board_options(command, "side of one square in mm")
    command.add_argument("-o", "--output", type=Path, default=Path("board.svg"))
    command.set_defaults(run=_board)

    command = commands.add_parser("calibrate", help="find the camera parameters")
    command.add_argument("images", nargs="+", type=Path, help="photos of the chessboard")
    _add_board_options(command)
    command.add_argument("-o", "--output", type=Path, default=Path("camera.json"))
    command.set_defaults(run=_calibrate)

    command = commands.add_parser("undistort", help="remove lens distortion from images")
    command.add_argument("camera", type=Path, help="file written by `cglib calibrate`")
    command.add_argument("images", nargs="+", type=Path)
    command.add_argument("-o", "--output", type=Path, required=True, help="output folder")
    command.add_argument("--keep-all", action="store_true", help="keep all pixels, black borders")
    command.set_defaults(run=_undistort)

    command = commands.add_parser("measure", help="measure distances on a flat surface")
    command.add_argument("camera", type=Path, help="file written by `cglib calibrate`")
    command.add_argument("image", type=Path, help="photo with the chessboard on the surface")
    _add_board_options(command)
    command.add_argument(
        "--line",
        nargs=4,
        type=float,
        action="append",
        required=True,
        metavar=("X1", "Y1", "X2", "Y2"),
        help="two pixels of the original image, can be used many times",
    )
    command.set_defaults(run=_measure)

    command = commands.add_parser("web", help="open the web app, for this computer only")
    command.add_argument("--port", type=int, default=DEFAULT_PORT)
    command.add_argument("--no-browser", action="store_true", help="do not open the browser")
    command.set_defaults(run=lambda args: serve(args.port, open_browser=not args.no_browser))

    args = parser.parse_args(argv)
    try:
        args.run(args)
    except (ValueError, OSError) as error:
        print(f"cglib: {error}", file=sys.stderr)
        return 1
    return 0


def _add_board_options(
    command: argparse.ArgumentParser, square: str = "side of one square, e.g. mm"
) -> None:
    command.add_argument("--columns", type=int, required=True, help="inner corners in one row")
    command.add_argument("--rows", type=int, required=True, help="inner corners in one column")
    command.add_argument("--square", type=float, required=True, help=square)


def _chessboard(args: argparse.Namespace) -> Chessboard:
    return Chessboard(args.columns, args.rows, args.square)


def _board(args: argparse.Namespace) -> None:
    board = _chessboard(args)
    board.save_svg(args.output)
    print(f"{board.paper}\nsaved to {args.output}, print it at 100% (actual size)")


def _calibrate(args: argparse.Namespace) -> None:
    result = calibrate(args.images, _chessboard(args))
    for index, path in enumerate(args.images):
        if index in result.view_errors:
            print(f"{path}: error {result.view_errors[index]:.3f} px")
        else:
            print(f"{path}: board not found, image not used")
    result.camera.save(args.output)
    print(f"total error {result.error:.3f} px, saved to {args.output}")
    if result.tilt < LOW_TILT:
        print(
            "warning: the board has almost the same angle in all photos, so the camera can be "
            "wrong although the error is low.\nAdd photos with the board tilted to the left, "
            "right, top and bottom."
        )
    if result.uncovered > LARGE_GAP:
        print(_coverage_warning(result))


def _coverage_warning(result: Calibration) -> str:
    lines = "\n".join(
        "  " + " ".join("#" if count else "." for count in row) for row in result.coverage
    )
    return (
        f"warning: {result.uncovered:.0%} of the picture never had a board corner, so the camera "
        "is less accurate there.\nTake more photos with the board in the parts marked with a "
        f"point:\n{lines}"
    )


def _measure(args: argparse.Namespace) -> None:
    camera = Camera.load(args.camera)
    plane = Plane.from_image(camera, _chessboard(args), read_image(args.image))
    for line in args.line:
        if not camera.contains(np.reshape(line, (2, 2))):
            raise ValueError(f"a point is outside the {camera.width}x{camera.height} image")
        x1, y1, x2, y2 = line
        distance = plane.distance(np.array([x1, y1]), np.array([x2, y2]))
        print(f"({x1:g}, {y1:g}) to ({x2:g}, {y2:g}): {distance:.2f}")


def _undistort(args: argparse.Namespace) -> None:
    undistort = Undistorter(Camera.load(args.camera), keep_all=args.keep_all)
    args.output.mkdir(parents=True, exist_ok=True)
    for path in args.images:
        target = args.output / path.name
        if target.resolve() == path.resolve():
            raise ValueError(f"{target} would replace the original image, choose another folder")
        if not cv2.imwrite(str(target), undistort(read_image(path))):
            raise ValueError(f"cannot write image: {target}")
        print(target)


if __name__ == "__main__":
    sys.exit(main())
