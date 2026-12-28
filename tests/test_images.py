"""Tests on artificial photos, compared with the known camera."""

import cv2
import numpy as np
import pytest
from conftest import BOARD, CAMERA, POSES, photo, pose

from cglib import Calibration, Camera, Chessboard, Plane, Undistorter, calibrate
from cglib.calibration import LOW_TILT, calibrate_corners
from cglib.cli import main
from cglib.examples import EDGE_POSES, PLATE, TABLE_POSE, paint_board_on_table, plate_corners


@pytest.fixture(scope="module")
def result(photos):
    blank = np.full_like(photos[0], 200)
    return calibrate([*photos[:3], blank, *photos[3:]], BOARD)


def test_detects_corners(photos):
    rotation, translation = POSES[1]
    expected = CAMERA.project(BOARD.points @ rotation.T + translation)
    found = BOARD.detect(photos[1])
    error = min(np.abs(found - expected).max(), np.abs(found[::-1] - expected).max())
    assert error < 0.3


def test_calibrate_finds_the_known_camera(result):
    np.testing.assert_allclose(result.camera.matrix, CAMERA.matrix, atol=4)
    assert result.error < 0.2
    pixels = np.array([[50, 50], [900, 60], [480, 360], [60, 660], [900, 660]], dtype=float)
    # Compare the directions the pixels look in, relative to the picture centre.
    difference = result.camera.rays(pixels) - CAMERA.rays(pixels)
    difference -= difference[2]
    assert np.abs(difference).max() < 0.004


def test_calibrate_reports_images_without_a_board(result):
    assert result.rejected == [3]
    assert sorted(result.view_errors) == [0, 1, 2, 4, 5, 6, 7, 8]


def test_calibrate_rejects_too_few_or_mixed_images(photos):
    with pytest.raises(ValueError, match="at least 4"):
        calibrate(photos[:2], BOARD)
    with pytest.raises(ValueError, match="at least 4"):
        calibrate([], BOARD)
    with pytest.raises(ValueError, match="first image"):
        calibrate([photos[0], photos[1][:-10]], BOARD)


def test_coverage_counts_the_corners_in_each_part(result):
    assert result.coverage.shape == (6, 8)
    assert result.coverage.sum() == 8 * 54
    assert not result.coverage[0].any()  # no photo has corners at the top
    assert result.uncovered == np.mean(result.coverage == 0) > 0.25
    # The board of the first photo is in the middle of the picture.
    corners = BOARD.detect(photo(*POSES[0]))
    alone = calibrate_corners(dict.fromkeys(range(4), corners), CAMERA.size, BOARD).coverage
    assert alone[2:4, 3:5].all()


def test_photos_near_the_edges_cover_the_picture(photos):
    result = calibrate([*photos, *(photo(*p) for p in EDGE_POSES)], BOARD)
    assert result.uncovered == 0


def test_calibration_can_be_made_without_coverage(result):
    old = Calibration(result.camera, 0.1, {}, [])
    assert old.uncovered == 1
    assert old.coverage.shape == (6, 8)


def test_calibrate_explains_corners_that_make_no_sense():
    line = np.column_stack([np.arange(54), np.zeros(54)]) + 100.0
    with pytest.raises(ValueError):
        calibrate_corners(dict.fromkeys(range(4), line), CAMERA.size, BOARD)


def test_undistort_makes_lines_straight(photos):
    def bend(image):
        rows = BOARD.detect(image).reshape(BOARD.rows, BOARD.columns, 2)
        worst = 0.0
        for row in rows:
            direction = (row[-1] - row[0]) / np.linalg.norm(row[-1] - row[0])
            offset = row - row[0]
            worst = max(worst, np.abs(offset @ [-direction[1], direction[0]]).max())
        return worst

    undistort = Undistorter(CAMERA)
    assert bend(photos[0]) > 1.5
    assert bend(undistort(photos[0])) < 0.3
    assert not undistort.camera.distortion.any()


def test_undistort_borders_and_size():
    white = np.full((720, 960, 3), 255, np.uint8)
    assert Undistorter(CAMERA)(white).min() > 240
    assert Undistorter(CAMERA, keep_all=True)(white).min() == 0
    with pytest.raises(ValueError, match="the camera is 960x720"):
        Undistorter(CAMERA)(white[:-1])


def test_plane_measures_real_distances():
    rotation, translation = pose(35, 10, 5, 0, 0, 500)
    plane = Plane.from_image(CAMERA, BOARD, photo(rotation, translation))
    # Two points on the surface, outside the board, 250 apart.
    surface = np.array([[-20.0, -30.0, 0], [130.0, 170.0, 0]])
    a, b = CAMERA.project(surface @ rotation.T + translation)
    assert plane.distance(a, b) == pytest.approx(250, abs=1)


def test_plane_errors():
    with pytest.raises(ValueError, match="not found"):
        Plane.from_image(CAMERA, BOARD, np.full((720, 960), 200, np.uint8))
    side = Plane(CAMERA, cv2.Rodrigues(np.radians([90.0, 0, 0]))[0], [0, 100, 0])
    with pytest.raises(ValueError, match="does not see"):
        side.locate([[470, 0]])


def test_chessboard_rejects_wrong_sizes():
    with pytest.raises(ValueError):
        Chessboard(2, 6, 25)
    with pytest.raises(ValueError):
        Chessboard(9, 6, 0)


def test_command_line(photos, tmp_path, capsys):
    paths = []
    for i, image in enumerate(photos[:5]):
        paths.append(str(tmp_path / f"{i}.png"))
        cv2.imwrite(paths[-1], image)
    camera = str(tmp_path / "camera.json")

    options = ["--columns", "9", "--rows", "6", "--square", "25", "-o", camera]
    assert main(["calibrate", *paths, *options]) == 0
    assert "total error" in capsys.readouterr().out
    assert Camera.load(camera).size == CAMERA.size

    assert main(["undistort", camera, paths[0], "-o", str(tmp_path / "out")]) == 0
    assert cv2.imread(str(tmp_path / "out" / "0.png")).shape == (720, 960, 3)

    assert main(["undistort", camera, paths[0], "-o", str(tmp_path)]) == 1
    assert "would replace" in capsys.readouterr().err
    assert main(["undistort", camera, "missing.png", "-o", str(tmp_path / "out")]) == 1


def test_calibrate_command_warns_about_parts_without_a_board(photos, tmp_path, capsys):
    paths = [str(tmp_path / f"{i}.png") for i in range(12)]
    for path, image in zip(paths, [*photos, *(photo(*p) for p in EDGE_POSES)], strict=True):
        cv2.imwrite(path, image)
    options = ["--columns", "9", "--rows", "6", "--square", "25", "-o", str(tmp_path / "c.json")]
    assert main(["calibrate", *paths[:8], *options]) == 0
    output = capsys.readouterr().out
    assert "warning: 52% of the picture never had a board corner" in output
    assert output.endswith("  . . . . . . . .\n")
    assert main(["calibrate", *paths, *options]) == 0
    assert "warning" not in capsys.readouterr().out


def test_measure_command(tmp_path, capsys):
    camera, image = str(tmp_path / "camera.json"), str(tmp_path / "board.png")
    CAMERA.save(camera)
    cv2.imwrite(image, photo(*TABLE_POSE, paint_board_on_table))
    options = ["measure", camera, image, "--columns", "9", "--rows", "6", "--square", "25"]
    a, b, c, _ = plate_corners()
    assert main([*options, "--line", *map(str, [*a, *b]), "--line", *map(str, [*b, *c])]) == 0
    lines = capsys.readouterr().out.splitlines()
    measured = [float(line.split(": ")[1]) for line in lines]
    assert measured == pytest.approx(PLATE, abs=0.2)

    assert main([*options, "--line", "10", "10", "2000", "10"]) == 1
    assert "outside the 960x720 image" in capsys.readouterr().err


def test_detect_accepts_common_image_types(photos):
    expected = BOARD.detect(photos[0])
    for channels in (1, 3, 4):
        image = np.repeat(photos[0][:, :, None], channels, axis=2)
        np.testing.assert_allclose(BOARD.detect(image), expected, atol=0.1)


@pytest.mark.parametrize(
    "image",
    [None, np.zeros((9, 9)), np.zeros((0, 0), np.uint8), np.zeros((9, 9, 2), np.uint8)],
)
def test_detect_rejects_other_input(image):
    with pytest.raises(ValueError, match="image must"):
        BOARD.detect(image)


def test_plane_rejects_another_image_size():
    with pytest.raises(ValueError, match="size of the camera"):
        Plane.from_image(CAMERA, BOARD, np.zeros((10, 10), np.uint8))


def test_a_board_that_is_never_tilted_is_reported(result, tmp_path, capsys):
    places = [(0, 0), (-150, -90), (150, -90), (-150, 90), (150, 90)]
    files = []
    for x, y in places:
        files.append(str(tmp_path / f"{x}_{y}.png"))
        cv2.imwrite(files[-1], photo(*pose(0, 0, 0, x, y, 700)))
    flat = calibrate(files, BOARD)
    assert flat.error < 0.5  # the error alone does not show the problem
    assert flat.tilt < LOW_TILT < result.tilt

    command = ["calibrate", *files, "--columns", "9", "--rows", "6", "--square", "25"]
    assert main([*command, "-o", str(tmp_path / "camera.json")]) == 0
    assert "almost the same angle" in capsys.readouterr().out


def test_plane_rejects_corners_that_are_all_the_same():
    with pytest.raises(ValueError, match="could not be computed"):
        Plane.from_corners(CAMERA, BOARD, np.full((54, 2), 100.0))
