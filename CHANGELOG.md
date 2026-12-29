# Changelog

Versions follow [Semantic Versioning](https://semver.org).

## 0.2.0

- CGLib is on PyPI: `pip install apollume-cglib`. The import name stays `cglib`. If you installed 0.1.0 from GitHub, run `pip uninstall cglib` first
- `cglib web`: a web app on your own computer to calibrate, correct pictures and measure, with example photos
- `cglib board` and `Chessboard.save_svg`: a chessboard to print, in true size
- `cglib measure`: distances between pixels on a flat surface
- `Calibration.coverage` and `Calibration.uncovered`: where the board was seen. `cglib calibrate` warns when a large part of the picture was never covered
- `Calibration.tilt`: the largest angle of the board between two photos. The command and the web app warn when the board was never tilted, because the camera can then be wrong although the error is low
- `Plane.from_corners`, `Camera.contains`, `Camera.to_dict` and `Camera.from_dict`
- `cglib.examples`: artificial photos from a known camera
- A `Camera` with an impossible size, or a matrix without an inverse, gives a clear error

## 0.1.0

First release.

- `calibrate`: camera parameters from photos of a chessboard
- `Undistorter`: removes lens distortion from images and video frames
- `Plane`: real distances on a flat surface
- `Camera`: projection, resizing, saving and loading
- `cglib calibrate` and `cglib undistort` commands
