"""Artificial photos from a camera whose true parameters are known.

They let anybody try CGLib without a camera, and the tests compare results with the true values.
"""

from __future__ import annotations

from collections.abc import Callable
from functools import cache

import cv2
import numpy as np

from cglib.camera import Camera
from cglib.chessboard import Chessboard

Pose = tuple[np.ndarray, np.ndarray]
#: Gives the brightness (N,) of positions on the surface (N, 2).
Paint = Callable[[np.ndarray], np.ndarray]

BOARD = Chessboard(columns=9, rows=6, square_size=25.0)
CAMERA = Camera(
    width=960,
    height=720,
    matrix=np.array([[800.0, 0, 470.0], [0, 805.0, 365.0], [0, 0, 1]]),
    distortion=np.array([-0.25, 0.08, 0.001, -0.0008, 0.0]),
)

#: Side of the squares drawn on the table, and size of the plate that lies on it, in mm.
TABLE_LINES = 50.0
PLATE = (120.0, 80.0)
_PLATE_CENTRE = np.array([95.0, 60.0])
_PLATE_TURN = np.radians(20.0)


def pose(tilt_x: float, tilt_y: float, turn: float, x: float, y: float, z: float) -> Pose:
    """Rotation and translation of a board whose centre is at (x, y, z), angles in degrees."""
    rotation = cv2.Rodrigues(np.radians([0.0, 0.0, turn]))[0]
    rotation = cv2.Rodrigues(np.radians([tilt_x, tilt_y, 0.0]))[0] @ rotation
    centre = np.array([(BOARD.columns - 1) / 2, (BOARD.rows - 1) / 2, 0]) * BOARD.square_size
    return rotation, np.array([x, y, z], dtype=float) - rotation @ centre


TABLE_POSE = pose(32, 6, 4, 0, 10, 520)


def paint_board(positions: np.ndarray, background: np.ndarray | float = 95.0) -> np.ndarray:
    """The chessboard on white paper, with a margin of one square."""
    column, row = np.floor(positions / BOARD.square_size).astype(np.int32).T + 1
    # The outer squares have the numbers 0 and BOARD.columns or BOARD.rows.
    beside = np.maximum(np.abs(2 * column - BOARD.columns) - BOARD.columns, 0)
    below = np.maximum(np.abs(2 * row - BOARD.rows) - BOARD.rows, 0)
    outside = np.maximum(beside, below)  # 0 on the board, 2 on the margin, then more
    dark = (outside == 0) & ((column + row) % 2 == 0)
    return np.where(dark, 30.0, np.where(outside <= 2, 220.0, background))


def paint_table(positions: np.ndarray) -> np.ndarray:
    """A table with straight lines and one plate."""
    # plate_corners() goes the other way: from the plate to the table.
    on_plate = np.abs((positions - _PLATE_CENTRE) @ _plate_rotation().T) < np.array(PLATE) / 2
    return np.where(on_plate[:, 0] & on_plate[:, 1], 215.0, _table(positions))


def paint_board_on_table(positions: np.ndarray) -> np.ndarray:
    """The chessboard, lying on the same table without the plate."""
    return paint_board(positions, _table(positions))


def _table(positions: np.ndarray) -> np.ndarray:
    to_line = np.abs((positions + TABLE_LINES / 2) % TABLE_LINES - TABLE_LINES / 2)
    table: np.ndarray = np.where(to_line.min(axis=1) < 0.8, 70.0, 120.0)
    return table


def plate_corners() -> np.ndarray:
    """Pixel of each corner of the plate in the table picture (4, 2)."""
    half = np.array([[-1, -1], [1, -1], [1, 1], [-1, 1]]) * np.array(PLATE) / 2
    on_table = np.column_stack([half @ _plate_rotation() + _PLATE_CENTRE, np.zeros(4)])
    rotation, translation = TABLE_POSE
    return CAMERA.project(on_table @ rotation.T + translation)


def _plate_rotation() -> np.ndarray:
    cos, sin = np.cos(_PLATE_TURN), np.sin(_PLATE_TURN)
    return np.array([[cos, sin], [-sin, cos]])


@cache
def _pixel_rays() -> list[np.ndarray]:
    """Rays through 3 x 3 points inside every pixel, for smooth edges."""
    u, v = np.meshgrid(np.arange(CAMERA.width), np.arange(CAMERA.height))
    pixels = np.column_stack([u.ravel(), v.ravel()])
    offsets = (-1 / 3, 0, 1 / 3)
    # 32-bit numbers are precise enough to draw, and twice as fast.
    return [
        CAMERA.rays(pixels + np.array([dx, dy])).astype(np.float32)
        for dy in offsets
        for dx in offsets
    ]


def photo(rotation: np.ndarray, translation: np.ndarray, paint: Paint = paint_board) -> np.ndarray:
    """Draw a surface: follow the rays of each pixel to it and read the brightness there."""
    image = np.zeros((CAMERA.height, CAMERA.width))
    offset = (translation @ rotation).astype(np.float32)
    turn = rotation.astype(np.float32)
    for rays in _pixel_rays():
        directions = rays @ turn  # as seen from the surface, where z = 0
        positions = directions[:, :2] * (offset[2] / directions[:, 2:]) - offset[:2]
        image += paint(positions).reshape(image.shape)
    noise = np.random.default_rng(0).normal(0, 2, image.shape)
    drawn: np.ndarray = np.clip(image / 9 + noise, 0, 255).astype(np.uint8)
    return drawn


#: Poses of the board in the photos for the calibration.
POSES = [
    pose(0, 0, 0, 0, 0, 420),
    pose(30, 0, 5, -60, -40, 450),
    pose(-30, 5, 0, 60, 40, 450),
    pose(0, 32, -5, -70, 40, 460),
    pose(5, -32, 0, 70, -40, 460),
    pose(25, 25, 10, 0, 60, 480),
    pose(-25, 25, -10, -90, 0, 480),
    pose(20, -25, 85, 60, 0, 520),
]
#: More poses, near the edges of the picture.
EDGE_POSES = [
    pose(12, -14, 2, -152, -112, 440),
    pose(12, 14, -2, 148, -112, 440),
    pose(-12, -14, 3, -152, 112, 440),
    pose(-12, 14, -3, 148, 112, 440),
]
#: A part of the board is outside the picture, so it cannot be found.
CUT_POSE = pose(10, 10, 15, 230, 60, 450)
