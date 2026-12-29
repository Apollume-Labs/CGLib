![Apollume CGLib. Calibrate a camera, remove lens distortion and measure on a flat surface. Created by Zakariae Mrabet.](https://raw.githubusercontent.com/Apollume-Labs/CGLib/main/.github/images/banner.png)

# CGLib: camera calibration and measurement in Python

[![tests](https://github.com/Apollume-Labs/CGLib/actions/workflows/tests.yml/badge.svg)](https://github.com/Apollume-Labs/CGLib/actions/workflows/tests.yml)

CGLib (Camera Geometry Library) is a small Python library for fixed industrial cameras, built on OpenCV. It does three things:

1. **Calibrate** a camera from photos of a chessboard.
2. **Undistort** images and video frames.
3. **Measure** real distances on a flat surface, such as a table or a conveyor belt.

Use it from Python, from the command line, or in a [web app](#web-app) that runs on your computer.

## Install

```bash
pip install apollume-cglib
```

You need Python 3.10 or newer.

In Python, the name is `cglib`: `import cglib`. Do not run `pip install cglib`, which installs a different project with the same name.

## Web app

```bash
cglib web
```

![The web app after a calibration with the example photos. It shows the error of each photo, the average error and where the board was seen.](https://raw.githubusercontent.com/Apollume-Labs/CGLib/main/.github/images/web-app.png)

Your browser opens a page with three steps: calibrate, correct and measure. You don't need to write Python. "Try with example photos" draws artificial photos, so you can try every step without a camera.

Your photos never leave your computer. The page works without internet, and other computers cannot open it. Nothing is kept when you close the page, so save `camera.json`. Use `--port` when another program already uses port 8765, and `--no-browser` to open the address yourself.

## Print a board

```bash
cglib board --columns 9 --rows 6 --square 20 -o board.svg
```

Open the file in a browser and print it at 100% (actual size), on the paper and in the direction (landscape or portrait) that the command names. Then check the line at the bottom of the page with a ruler. The command says when the board does not fit on A4 paper. In Python, use `board.save_svg("board.svg")`.

## Calibrate

Glue the board to something flat. Take 10 to 20 photos with the same zoom and focus, with the board tilted and in every part of the picture.

```python
from pathlib import Path
from cglib import Chessboard, calibrate

# Inner corners, where four squares meet: a board of 10 x 7 squares has 9 x 6.
board = Chessboard(columns=9, rows=6, square_size=20.0)  # 20 mm

result = calibrate(sorted(Path("photos").glob("*.png")), board)
print(result.error)  # average error in pixels, lower is better
print(result.view_errors)  # error of each photo, to find the bad ones
print(result.rejected)  # photos where the board was not found
print(result.uncovered)  # share of the picture without any board corner, 0 is best
result.camera.save("camera.json")
```

A low error is not enough. The board must also be tilted to different sides: when all photos show it from the same angle, the camera can be 20% wrong with a very low error. `result.tilt` is the largest angle between two photos, in degrees. It should be above 15.

The camera is less accurate in the parts of the picture where the board was never seen. `result.coverage` counts the corners in 6 rows and 8 columns of the picture.

## Undistort

The pixel map is computed once, so the same object can process every frame of a video.

```python
import cv2
from cglib import Camera, Undistorter

undistort = Undistorter(Camera.load("camera.json"))
straight = undistort(cv2.imread("frame.png"))
```

`undistort.camera` is the camera of the corrected images. Use it for any later computation on them.

## Measure on a flat surface

Put the chessboard on the surface once, with the camera in its final position:

```python
import cv2
from cglib import Camera, Chessboard, Plane

board = Chessboard(columns=9, rows=6, square_size=20.0)
belt = Plane.from_image(Camera.load("camera.json"), board, cv2.imread("board_on_belt.png"))

belt.distance((412, 300), (655, 318))  # in mm, because square_size is in mm
```

Give pixels of the original image, not of the undistorted one. Only points on the surface are measured correctly. The top of a thick object is closer to the camera, so it looks larger than it is.

## Command line

```bash
cglib board --columns 9 --rows 6 --square 20 -o board.svg
cglib calibrate photos/*.png --columns 9 --rows 6 --square 20 -o camera.json
cglib undistort camera.json frames/*.png -o corrected/
cglib measure camera.json board_on_belt.png --columns 9 --rows 6 --square 20 --line 412 300 655 318
cglib web
```

`--line` takes two pixels, x and y of each. Repeat it to measure more lines.

## Errors

CGLib raises `ValueError` with a clear message when an image has the wrong type or size, when the board is not found, or when a camera file is not valid. A `Camera` cannot change after it is made, so threads can share it.

## How it is tested

The tests draw artificial photos of a chessboard with a known camera, then check that CGLib finds that camera again and measures the right distances. They also draw the board to print and find its corners, and send real requests to the web app. They run on Linux, Windows and macOS, with Python 3.10 and 3.13. It has not been compared with a calibrated industrial camera yet. Check the accuracy on your own setup before you rely on it.

## Limits

- Standard lenses only. Fisheye lenses are not supported.
- One camera at a time. There is no stereo calibration.
- Chessboards only, and the whole board must be visible.
- The web app reads PNG, JPEG, BMP, TIFF and WebP, up to 100 MB and 100 million pixels for each picture, and up to 100 photos for a calibration. It does not read HEIC, the usual format of an iPhone.
- The web app is for one person on one computer. Do not make it available on a network.

## Contributing

See [CONTRIBUTING.md](https://github.com/Apollume-Labs/CGLib/blob/main/CONTRIBUTING.md) for the branch and commit rules, and for good first contributions. Report security problems as described in [SECURITY.md](https://github.com/Apollume-Labs/CGLib/blob/main/SECURITY.md). Changes are listed in [CHANGELOG.md](https://github.com/Apollume-Labs/CGLib/blob/main/CHANGELOG.md).

## About

An open source project by [Apollume](https://apollume.com), an AI engineering studio. Created by [Zakariae Mrabet](https://github.com/zakarm).

More from Apollume: [tinytransformer](https://github.com/Apollume-Labs/tinytransformer), a transformer written from scratch in C++17.

## License

[MIT](https://github.com/Apollume-Labs/CGLib/blob/main/LICENSE). The web app contains the Geist font, under the [SIL Open Font License](https://github.com/Apollume-Labs/CGLib/blob/main/cglib/web/static/Geist-LICENSE.txt).
