"""Artificial photos of a chessboard from a camera whose true parameters are known."""

import pytest

from cglib.examples import BOARD, CAMERA, POSES, photo, pose

__all__ = ["BOARD", "CAMERA", "POSES", "photo", "pose"]


@pytest.fixture(scope="session")
def photos():
    return [photo(*p) for p in POSES]
