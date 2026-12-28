"""Finding the camera parameters from photos of a chessboard."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from cglib.camera import Camera
from cglib.chessboard import Chessboard

MIN_VIEWS = 4
COVERAGE_SHAPE = (6, 8)  # rows and columns of the coverage grid
LARGE_GAP = 0.25  # share of the picture without corners that deserves a warning
LOW_TILT = 15.0  # degrees; with less, a wrong focal length gives an equally low error


@dataclass(frozen=True, eq=False)
class Calibration:
    """Result of calibrate().

    camera: the calibrated camera.
    error: root mean square reprojection error over all corners, in pixels.
    view_errors: the same error for each image used, by image index.
    rejected: indexes of the images where the board was not found.
    coverage: number of board corners seen in each part of the picture, over all the images
        used. The picture is divided into 6 rows and 8 columns.
    tilt: largest angle between the board in two images, in degrees. When it is small, the focal
        length can be very wrong although the error is low.
    """

    camera: Camera
    error: float
    view_errors: dict[int, float]
    rejected: list[int]
    coverage: np.ndarray = field(default_factory=lambda: np.zeros(COVERAGE_SHAPE, dtype=int))
    tilt: float = float("nan")

    @property
    def uncovered(self) -> float:
        """Share of the picture, from 0 to 1, where no board corner was ever seen."""
        return float(np.mean(self.coverage == 0))


def calibrate(images: Iterable[np.ndarray | str | Path], board: Chessboard) -> Calibration:
    """Calibrate a camera from images (arrays or file paths) of one chessboard.

    All images must come from the same camera, with the same size, zoom and focus.
    Use 10 to 20 images, with the board tilted and in every part of the picture.
    """
    size: tuple[int, int] | None = None
    corners: dict[int, np.ndarray] = {}
    rejected: list[int] = []

    for index, source in enumerate(images):
        image = read_image(source) if isinstance(source, (str, Path)) else source
        found = board.detect(image)
        image_size = (image.shape[1], image.shape[0])
        if size is not None and image_size != size:
            raise ValueError(f"image {index} is {image_size}, but the first image is {size}")
        size = image_size
        if found is None:
            rejected.append(index)
        else:
            corners[index] = found

    return calibrate_corners(corners, size or (0, 0), board, rejected)


def calibrate_corners(
    corners: Mapping[int, np.ndarray],
    size: tuple[int, int],
    board: Chessboard,
    rejected: Iterable[int] = (),
) -> Calibration:
    """Calibrate from corners that Chessboard.detect() already found, by image index.

    size: (width, height) of the images.
    rejected: indexes of the images without a board, copied to the result.
    """
    if len(corners) < MIN_VIEWS:
        raise ValueError(
            f"the board was found in {len(corners)} image(s), at least {MIN_VIEWS} are needed"
        )

    try:
        error, matrix, distortion, rotations, _, _, _, view_errors = cv2.calibrateCameraExtended(
            [board.points] * len(corners),
            [found.reshape(-1, 1, 2).astype(np.float32) for found in corners.values()],
            size,
            np.eye(3),  # filled by OpenCV, not used as a first guess
            np.zeros(5),
        )
    except cv2.error as problem:
        raise ValueError(
            "the camera could not be computed, use photos with the board tilted in different ways"
        ) from problem
    return Calibration(
        camera=Camera(size[0], size[1], matrix, distortion),
        error=float(error),
        view_errors=dict(zip(corners, view_errors.ravel().tolist(), strict=True)),
        rejected=list(rejected),
        coverage=_coverage(corners.values(), size),
        tilt=_tilt(rotations),
    )


def _tilt(rotations: Iterable[np.ndarray]) -> float:
    normals = np.array([cv2.Rodrigues(rotation)[0][:, 2] for rotation in rotations])
    return float(np.degrees(np.arccos(np.clip((normals @ normals.T).min(), -1, 1))))


def _coverage(corners: Iterable[np.ndarray], size: tuple[int, int]) -> np.ndarray:
    rows, columns = COVERAGE_SHAPE
    grid = np.zeros(COVERAGE_SHAPE, dtype=int)
    for found in corners:
        # Pixel centres are at whole numbers, so the image starts at -0.5.
        cells = np.floor((found + 0.5) / size * (columns, rows)).astype(int)
        cells = np.clip(cells, 0, (columns - 1, rows - 1))
        np.add.at(grid, (cells[:, 1], cells[:, 0]), 1)
    return grid


def read_image(path: str | Path) -> np.ndarray:
    """Read an image file, with an error instead of None when it fails."""
    image = cv2.imread(str(path))
    if image is None:
        raise ValueError(f"cannot read image: {path}")
    return image
