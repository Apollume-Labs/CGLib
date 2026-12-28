"""What the page can ask for. Bytes and JSON values in, bytes and JSON values out.

Nothing is remembered between two calls: the page sends the camera and the picture each time.
Wrong input raises ValueError, with a sentence that the page can show.
"""

from __future__ import annotations

import math
from functools import cache
from typing import Any

import cv2
import numpy as np

from cglib import examples
from cglib.calibration import LARGE_GAP, LOW_TILT, calibrate_corners
from cglib.camera import Camera
from cglib.chessboard import Chessboard
from cglib.plane import Plane
from cglib.undistort import Undistorter
from cglib.web.image_size import image_size

MAX_PIXELS = 100_000_000
MAX_PHOTOS = 100
MAX_CORNERS = 50  # in one row or column

GOOD_ERROR = 0.5
HIGH_ERROR = 1.0

Json = dict[str, Any]

_CALIBRATION_POSES = [*examples.POSES, *examples.EDGE_POSES, examples.CUT_POSE]
_BOARD_PICTURE = "example_board_on_table.png"
_TABLE_PICTURE = "example_table.png"


def detect(picture: bytes, columns: object, rows: object) -> Json:
    """Size of a picture and its board corners, or None when the board is not found."""
    board = _board({"columns": columns, "rows": rows, "square": 1})
    image = _decode(picture)
    corners = board.detect(image)
    return {
        "width": image.shape[1],
        "height": image.shape[0],
        "corners": None if corners is None else corners.tolist(),
    }


def calibrate(data: Json) -> Json:
    """Camera from {"board", "width", "height", "views": [corners, ...]}."""
    board = _board(_get(data, "board"))
    size = _whole(data, "width"), _whole(data, "height")
    views = _get(data, "views")
    if not isinstance(views, list):
        raise ValueError("views must be a list")
    if len(views) > MAX_PHOTOS:
        raise ValueError(f"use at most {MAX_PHOTOS} photos")
    corners = {index: _corners(view, board, size) for index, view in enumerate(views)}
    result = calibrate_corners(corners, size, board)
    return {
        **describe(result.camera.to_dict()),
        "error": result.error,
        "verdict": _verdict(result.error, result.tilt),
        "tilt": result.tilt,
        "view_errors": [result.view_errors[index] for index in corners],
        "coverage": result.coverage.tolist(),
        "uncovered": result.uncovered,
        "large_gap": result.uncovered > LARGE_GAP,
    }


def describe(camera: object) -> Json:
    """Check a camera file. Returns it with its field of view in degrees."""
    checked = _camera(camera)
    return {"camera": checked.to_dict(), "field_of_view": list(checked.field_of_view)}


def undistort(picture: bytes, camera: object, keep_all: bool) -> bytes:
    """The corrected picture, as PNG."""
    checked = _camera(camera)
    image = _decode(picture)
    # Before the pixel maps are made, because a camera file can ask for a huge size.
    _same_size(image, checked)
    return _png(Undistorter(checked, keep_all)(image))


def preview(picture: bytes) -> bytes:
    """The same picture as PNG, for formats that a browser cannot show, such as TIFF."""
    return _png(_decode(picture))


def surface(data: Json) -> Json:
    """Position of a surface from {"camera", "board", "corners"}."""
    camera, board = _camera(_get(data, "camera")), _board(_get(data, "board"))
    plane = Plane.from_corners(camera, board, _corners(_get(data, "corners"), board, camera.size))
    return {"rotation": plane.rotation.tolist(), "translation": plane.translation.tolist()}


def measure(data: Json) -> Json:
    """Distance from {"camera", "surface", "line": [[x, y], [x, y]]}."""
    camera, position = _camera(_get(data, "camera")), _get(data, "surface")
    plane = Plane(
        camera,
        _array(_get(position, "rotation"), (3, 3), "the rotation"),
        _array(_get(position, "translation"), (3,), "the translation"),
    )
    line = _array(_get(data, "line"), (2, 2), "the line")
    if not camera.contains(line):
        raise ValueError(
            f"a point is outside the picture, which is {camera.width} x {camera.height} pixels"
        )
    return {"distance": plane.distance(line[0], line[1])}


def board_file(columns: object, rows: object, square: object) -> Json:
    """The board to print, and the paper it needs."""
    board = _board({"columns": columns, "rows": rows, "square": square})
    return {"svg": board.to_svg(), "note": board.paper}


def example_list() -> Json:
    """Names and true sizes of the artificial pictures."""
    board = examples.BOARD
    return {
        "board": {"columns": board.columns, "rows": board.rows, "square": board.square_size},
        "photos": [_photo_name(index) for index in range(len(_CALIBRATION_POSES))],
        "board_picture": _BOARD_PICTURE,
        "picture": _TABLE_PICTURE,
        "plate": list(examples.PLATE),
        "table_lines": examples.TABLE_LINES,
    }


@cache  # at most the few pictures of example_list()
def example_picture(name: str) -> bytes:
    """One artificial picture, as PNG."""
    if name == _BOARD_PICTURE:
        return _png(examples.photo(*examples.TABLE_POSE, examples.paint_board_on_table))
    if name == _TABLE_PICTURE:
        return _png(examples.photo(*examples.TABLE_POSE, examples.paint_table))
    for index, pose in enumerate(_CALIBRATION_POSES):
        if name == _photo_name(index):
            return _png(examples.photo(*pose))
    raise ValueError("there is no example picture with this name")


def _photo_name(index: int) -> str:
    return f"example_{index + 1:02}.png"


def _verdict(error: float, tilt: float) -> str:
    if error < HIGH_ERROR and tilt < LOW_TILT:
        return (
            "Do not use this camera yet. The board has almost the same angle in all photos, so the "
            "result can be wrong although the error is low. Add photos with the board tilted to "
            "the left, right, top and bottom."
        )
    if error < GOOD_ERROR:
        return f"Good. Below {GOOD_ERROR} px is normal for a sharp camera."
    if error < HIGH_ERROR:
        return "Not very good. Remove the photos with the highest error and calibrate again."
    return (
        "Bad. Check the board size, and that zoom and focus did not change between photos. "
        "Remove blurred photos."
    )


def _decode(picture: bytes) -> np.ndarray:
    width, height = image_size(picture)
    if width * height > MAX_PIXELS:
        raise ValueError(
            f"this picture is {width} x {height} pixels, "
            f"the limit is {MAX_PIXELS // 1_000_000} million pixels"
        )
    try:
        image = cv2.imdecode(np.frombuffer(picture, np.uint8), cv2.IMREAD_COLOR)
    except cv2.error:
        image = None
    if image is None:
        raise ValueError("this picture is damaged or its format is not supported")
    return image


def _png(image: np.ndarray) -> bytes:
    # Little compression: the picture only goes to a page on the same computer.
    return cv2.imencode(".png", image, [cv2.IMWRITE_PNG_COMPRESSION, 1])[1].tobytes()


def _same_size(image: np.ndarray, camera: Camera) -> None:
    if (image.shape[1], image.shape[0]) != camera.size:
        raise ValueError(
            f"this picture is {image.shape[1]} x {image.shape[0]} pixels, but the camera file is "
            f"for {camera.width} x {camera.height}. Use a picture from the same camera"
        )


def _camera(data: object) -> Camera:
    return Camera.from_dict(data, "this file")


def _board(data: object) -> Chessboard:
    board = Chessboard(_whole(data, "columns"), _whole(data, "rows"), _number(data, "square"))
    if max(board.columns, board.rows) > MAX_CORNERS:
        raise ValueError(f"use a board with at most {MAX_CORNERS} inner corners in a row")
    if not 0.01 <= board.square_size <= 10_000:
        raise ValueError("the square size must be between 0.01 and 10000 mm")
    return board


def _corners(values: object, board: Chessboard, size: tuple[int, int]) -> np.ndarray:
    corners = _array(values, (board.columns * board.rows, 2), "the corners of a photo")
    if (np.abs(corners) > 2 * max(size)).any():
        raise ValueError("the corners of a photo are outside the picture")
    return corners


def _array(values: object, shape: tuple[int, ...], name: str) -> np.ndarray:
    try:
        array = np.array(values, dtype=np.float64)
    except (TypeError, ValueError) as problem:
        raise ValueError(f"{name} must contain numbers") from problem
    if array.shape != shape or not np.isfinite(array).all():
        raise ValueError(f"{name} must contain {' x '.join(map(str, shape))} numbers")
    return array


def _get(data: object, key: str) -> Any:
    if not isinstance(data, dict) or key not in data:
        raise ValueError(f"{key} is missing")
    return data[key]


_LABELS = {
    "columns": "the inner corners in a row",
    "rows": "the inner corners in a column",
    "square": "the square size",
}


def _number(data: object, key: str) -> float:
    try:
        number = float(_get(data, key))
    except (TypeError, OverflowError, ValueError):
        number = math.nan
    if not math.isfinite(number):
        raise ValueError(f"{_LABELS.get(key, key)} must be a number")
    return number


def _whole(data: object, key: str) -> int:
    number = _number(data, key)
    if number != int(number) or not 0 < number < 1_000_000:
        raise ValueError(f"{_LABELS.get(key, key)} must be a whole number above 0")
    return int(number)
