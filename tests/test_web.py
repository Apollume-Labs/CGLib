"""The web app: its logic without HTTP, then the server over a real socket."""

import http.client
import json
import re
import socket
import struct
import threading
from urllib.parse import urlencode

import cv2
import numpy as np
import pytest
from conftest import BOARD, CAMERA

import cglib.web.server as web
from cglib import examples
from cglib.cli import main
from cglib.web import api
from cglib.web.image_size import image_size

BOARD_JSON = {"columns": 9, "rows": 6, "square": 25}
CAMERA_JSON = CAMERA.to_dict()


def png(image):
    return cv2.imencode(".png", image)[1].tobytes()


def decode(content):
    return cv2.imdecode(np.frombuffer(content, np.uint8), cv2.IMREAD_COLOR)


# Logic


def test_example_photos_to_a_camera_and_a_true_distance():
    """The same steps as the page: detect, calibrate, find the surface, measure."""
    names = api.example_list()
    found = [api.detect(api.example_picture(name), 9, 6) for name in names["photos"]]
    views = [photo["corners"] for photo in found if photo["corners"]]
    assert len(views) == 12  # the board of the last photo is cut
    assert found[-1] == {"width": 960, "height": 720, "corners": None}

    result = api.calibrate({"board": names["board"], "width": 960, "height": 720, "views": views})
    np.testing.assert_allclose(result["camera"]["matrix"], CAMERA.matrix, atol=1)
    assert result["error"] < 0.1
    assert result["verdict"].startswith("Good")
    assert len(result["view_errors"]) == 12
    assert result["uncovered"] == 0
    assert not result["large_gap"]
    assert result["field_of_view"] == pytest.approx(CAMERA.field_of_view, abs=0.1)

    corners = api.detect(api.example_picture(names["board_picture"]), 9, 6)["corners"]
    camera = result["camera"]
    position = api.surface({"camera": camera, "board": names["board"], "corners": corners})
    a, b, c, _ = examples.plate_corners().tolist()
    for line, truth in zip([[a, b], [b, c]], names["plate"], strict=True):
        measured = api.measure({"camera": camera, "surface": position, "line": line})
        assert measured["distance"] == pytest.approx(truth, abs=0.2)


def test_example_pictures_show_what_the_page_says():
    table = decode(api.example_picture("example_table.png"))
    x, y = examples.plate_corners().mean(axis=0).round().astype(int)
    assert table[y, x].min() > 200
    with pytest.raises(ValueError, match="no example"):
        api.example_picture("../secret.png")


def test_undistort_and_preview():
    white = png(np.full((720, 960, 3), 255, np.uint8))
    assert decode(api.undistort(white, CAMERA_JSON, False)).min() > 240
    assert decode(api.undistort(white, CAMERA_JSON, True)).min() == 0
    with pytest.raises(ValueError, match="Use a picture from the same camera"):
        api.undistort(png(np.zeros((10, 10), np.uint8)), CAMERA_JSON, False)
    tiff = cv2.imencode(".tiff", np.zeros((10, 20), np.uint8))[1].tobytes()
    assert api.preview(tiff).startswith(b"\x89PNG")


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"board": None}, "columns must|corners in a row must"),
        ({"board": {**BOARD_JSON, "columns": 9.5}}, "whole number"),
        ({"board": {**BOARD_JSON, "columns": 51}}, "at most 50"),
        ({"board": {**BOARD_JSON, "square": "a"}}, "square size must be a number"),
        ({"board": {**BOARD_JSON, "square": 1e9}}, "square size must be between"),
        ({"width": -1}, "width must be"),
        ({"views": 3}, "must be a list"),
        ({"views": [[]] * 101}, "at most 100"),
        ({"views": [[[1, 2]]] * 4}, "54 x 2 numbers"),
        ({"views": [[[1, "a"]]] * 4}, "contain numbers"),
        ({"views": [[[1e9, 0]] * 54] * 4}, "outside the picture"),
        ({"views": []}, "at least 4"),
    ],
)
def test_calibrate_rejects_wrong_values(change, message):
    data = {"board": BOARD_JSON, "width": 960, "height": 720, "views": [], **change}
    with pytest.raises(ValueError, match=message):
        api.calibrate(data)


def test_measure_rejects_wrong_values():
    position = {"rotation": np.eye(3).tolist(), "translation": [0, 0, 500]}
    data = {"camera": CAMERA_JSON, "surface": position, "line": [[0, 0], [10, 10]]}
    assert api.measure(data)["distance"] > 0
    with pytest.raises(ValueError, match="outside the picture"):
        api.measure({**data, "line": [[0, 0], [5000, 10]]})
    with pytest.raises(ValueError, match="translation"):
        api.measure({**data, "surface": {**position, "translation": [0, 0]}})
    with pytest.raises(ValueError, match="surface is missing"):
        api.measure({"camera": CAMERA_JSON})


def test_verdicts():
    cases = [(0.2, 60), (0.7, 60), (3, 60), (0.2, 2)]
    assert [api._verdict(error, tilt).split(".")[0] for error, tilt in cases] == [
        "Good",
        "Not very good",
        "Bad",
        "Do not use this camera yet",
    ]


# Size of a picture, before it is decoded


@pytest.mark.parametrize("kind", [".png", ".jpg", ".bmp", ".tiff", ".webp"])
def test_image_size(kind):
    content = cv2.imencode(kind, np.zeros((30, 50, 3), np.uint8))[1].tobytes()
    assert image_size(content) == (50, 30)
    with pytest.raises(ValueError, match="damaged"):
        image_size(content[:14])


def test_image_size_of_less_common_files():
    old_bmp = b"BM" + bytes(12) + struct.pack("<IHH", 12, 50, 30)
    assert image_size(old_bmp) == (50, 30)
    lossless = cv2.imencode(
        ".webp", np.zeros((30, 50, 3), np.uint8), [cv2.IMWRITE_WEBP_QUALITY, 101]
    )[1].tobytes()
    assert image_size(lossless) == (50, 30)
    extended = b"RIFF\0\0\0\0WEBPVP8X" + bytes(8) + b"\x31\0\0\x1d\0\0"
    assert image_size(extended) == (50, 30)
    lossy = b"RIFF\0\0\0\0WEBPVP8 " + bytes(10) + struct.pack("<HH", 50, 30)
    assert image_size(lossy) == (50, 30)
    motorola_tiff = b"MM\0*" + struct.pack(">IHHHIIHHII", 8, 2, 256, 4, 1, 50, 257, 4, 1, 30)
    assert image_size(motorola_tiff) == (50, 30)
    size = b"\xff\xc0\0\x11\x08" + struct.pack(">HH", 30, 50)
    assert image_size(b"\xff\xd8\xff\xd0\xff\xff\xe0\0\x04ab" + size) == (50, 30)
    with pytest.raises(ValueError, match="damaged"):
        image_size(b"\xff\xd8 not a marker")


def test_a_huge_picture_in_a_small_file_is_not_decoded(monkeypatch):
    monkeypatch.setattr(cv2, "imdecode", lambda *_: pytest.fail("decoded"))
    huge = b"\x89PNG\r\n\x1a\n" + bytes(8) + struct.pack(">II", 50_000, 50_000)
    with pytest.raises(ValueError, match="50000 x 50000 pixels, the limit is 100 million"):
        api.preview(huge)


def test_damaged_pictures():
    with pytest.raises(ValueError, match="damaged"):
        api.preview(b"\x89PNG\r\n\x1a\n" + bytes(8) + struct.pack(">II", 50, 30))
    with pytest.raises(ValueError, match="cannot be read"):
        api.preview(b"hello")


# Server


@pytest.fixture(scope="module")
def server():
    with web.Server(0) as running:
        thread = threading.Thread(target=running.serve_forever, daemon=True)
        thread.start()
        yield running
        running.shutdown()
        thread.join()


@pytest.fixture
def send(server):
    def request(method, path, body=None, **headers):
        connection = http.client.HTTPConnection("127.0.0.1", server.port, timeout=30)
        try:
            names = {name.replace("_", "-"): value for name, value in headers.items()}
            connection.request(method, path, body, names)
            response = connection.getresponse()
            return response, response.read()
        finally:
            connection.close()

    return request


def error(answer, status):
    response, content = answer
    assert response.status == status
    assert response.headers["Content-Type"] == "application/json"
    sentence = json.loads(content)["error"]
    assert sentence[0].isupper()
    assert sentence.endswith(".")
    return sentence


PICTURE = {"Content_Type": "application/octet-stream"}
JSON = {"Content_Type": "application/json"}


def test_page_and_its_files(send, server):
    response, content = send("GET", "/")
    assert response.status == 200
    assert response.headers["Content-Type"] == "text/html; charset=utf-8"
    page = content.decode()
    names = re.findall(r'(?:src|href)="([^"#]+)"', page)
    for script in server.files.values():
        names += re.findall(r'from "\./([^"]+)"', script.read_text("utf-8", errors="ignore"))
    assert {"app.js", "style.css", "page.js", "Geist-Variable.woff2"} <= set(names)
    for name in set(names):
        response, content = send("GET", f"/{name}")
        assert (response.status, name) == (200, name)
        assert content
    assert "http://" not in page.replace("http://www.w3.org", "")
    assert "https://" not in page


def test_security_headers_on_every_answer(send):
    for path in ("/", "/api/examples", "/missing"):
        headers = send("GET", path)[0].headers
        policy = headers["Content-Security-Policy"]
        assert "default-src 'none'" in policy
        assert "unsafe" not in policy
        assert "frame-ancestors 'none'" in policy
        assert headers["X-Content-Type-Options"] == "nosniff"
        assert headers["Cross-Origin-Resource-Policy"] == "same-origin"
        assert headers["Access-Control-Allow-Origin"] is None


@pytest.mark.parametrize(
    "path",
    [
        "/../server.py",
        "/%2e%2e/server.py",
        "/static/../../camera.py",
        "/..%5cserver.py",
        "//etc/passwd",
        "/api.py",
        "/api/none",
    ],
)
def test_no_other_file_is_served(send, path):
    assert "does not exist" in error(send("GET", path), 404)


def test_only_listens_on_this_computer(server):
    assert server.server_address[0] == "127.0.0.1"


def test_rejects_another_host_name(send, server):
    for host in ("example.com", f"example.com:{server.port}", "127.0.0.1", "127.0.0.1:1", ""):
        assert "only the CGLib page" in error(send("GET", "/", Host=host), 403).replace("O", "o")
    assert send("GET", "/", Host=f"LOCALHOST:{server.port}")[0].status == 200


def test_rejects_posts_from_another_site(send, server):
    body = json.dumps(CAMERA_JSON)
    others = (
        "https://example.com",
        "null",
        "http://127.0.0.1:1",
        f"https://localhost:{server.port}",
    )
    for origin in others:
        error(send("POST", "/api/camera", body, Origin=origin, **JSON), 403)
    own = f"http://127.0.0.1:{server.port}"
    assert send("POST", "/api/camera", body, Origin=own, **JSON)[0].status == 200


def test_usual_port_is_left_out_by_browsers(monkeypatch):
    monkeypatch.setattr(web.Server, "server_bind", lambda self: None)
    monkeypatch.setattr(web.Server, "server_activate", lambda self: None)
    with web.Server(80) as unbound:
        assert {"localhost", "127.0.0.1:80"} <= unbound.hosts


def test_requests_that_are_too_large_or_wrong(send, server, monkeypatch):
    monkeypatch.setattr(web, "MAX_BODY", 1000)
    monkeypatch.setattr(web, "MAX_JSON", 10)
    assert "too large" in error(send("POST", "/api/preview", bytes(1001), **PICTURE), 413)
    assert "too large" in error(send("POST", "/api/camera", bytes(11), **JSON), 413)
    # Another type makes a browser ask first, so a form on another site cannot send it.
    error(send("POST", "/api/camera", b"{}", Content_Type="text/plain"), 415)
    error(send("POST", "/api/none", b"{}", **JSON), 404)
    error(send("POST", "/api/camera", b"not json", **JSON), 400)
    error(send("POST", "/api/camera", None, Content_Length="-5", **JSON), 411)
    assert send("PUT", "/api/camera", b"{}")[0].status == 501


def test_api_over_http(send):
    photo = api.example_picture("example_01.png")
    size = urlencode({"columns": 9, "rows": 6})
    response, content = send("POST", f"/api/detect?{size}", photo, **PICTURE)
    corners = json.loads(content)["corners"]
    np.testing.assert_allclose(corners, BOARD.detect(decode(photo)))

    data = {"board": BOARD_JSON, "width": 960, "height": 720, "views": [corners]}
    assert "at least 4" in error(send("POST", "/api/calibrate", json.dumps(data), **JSON), 400)

    data = json.dumps({"camera": CAMERA_JSON, "board": BOARD_JSON, "corners": corners})
    position = json.loads(send("POST", "/api/surface", data, **JSON)[1])
    line = json.dumps(
        {"camera": CAMERA_JSON, "surface": position, "line": [corners[0], corners[8]]}
    )
    distance = json.loads(send("POST", "/api/measure", line, **JSON)[1])["distance"]
    assert distance == pytest.approx(200, abs=0.2)

    query = urlencode({"camera": json.dumps(CAMERA_JSON), "keep_all": "1"})
    response, content = send("POST", f"/api/undistort?{query}", photo, **PICTURE)
    assert response.headers["Content-Type"] == "image/png"
    assert decode(content).shape == (720, 960, 3)
    assert send("POST", "/api/preview", photo, **PICTURE)[1].startswith(b"\x89PNG")
    assert "not a valid JSON" in error(send("POST", "/api/undistort", photo, **PICTURE), 400)

    query = urlencode(BOARD_JSON)
    board = json.loads(send("GET", f"/api/board?{query}")[1])
    assert "does not fit on A4" in board["note"]
    assert "<svg" in board["svg"]
    assert "must be a number" in error(send("GET", "/api/board"), 400)
    name = json.loads(send("GET", "/api/examples")[1])["photos"][0]
    assert send("GET", f"/api/example?name={name}")[1] == photo


def test_problems_inside_do_not_stop_the_server(send, monkeypatch, capsys):
    def fail(problem):
        def raise_problem(*_):
            raise problem

        return raise_problem

    monkeypatch.setattr(api, "example_list", fail(RuntimeError("secret detail")))
    assert "secret" not in error(send("GET", "/api/examples"), 500)
    assert "secret detail" in capsys.readouterr().err
    monkeypatch.setattr(api, "example_list", fail(MemoryError()))
    assert "memory" in error(send("GET", "/api/examples"), 507)


def test_a_browser_that_leaves_is_not_an_error(server, capsys):
    with socket.create_connection(("127.0.0.1", server.port)) as connection:
        connection.sendall(
            f"POST /api/none HTTP/1.1\r\nHost: localhost:{server.port}\r\n"
            "Content-Length: 50\r\n\r\nhalf".encode()
        )
    for problem in (ConnectionResetError(), RuntimeError("real problem")):
        try:
            raise problem
        except Exception:
            server.handle_error(None, ("127.0.0.1", 1))
    printed = capsys.readouterr().err
    assert "ConnectionReset" not in printed
    assert "real problem" in printed


# Command


def test_web_command(monkeypatch, capsys):
    opened = []
    monkeypatch.setattr(web.webbrowser, "open", opened.append)

    def stop(self):
        raise KeyboardInterrupt

    monkeypatch.setattr(web.Server, "serve_forever", stop)
    assert main(["web", "--port", "0"]) == 0
    assert "Stopped" in capsys.readouterr().out
    assert re.fullmatch(r"http://127\.0\.0\.1:\d+/", opened.pop())
    assert main(["web", "--port", "0", "--no-browser"]) == 0
    assert not opened


def test_web_command_explains_a_wrong_port(server, capsys):
    assert main(["web", "--port", str(server.port), "--no-browser"]) == 1
    assert "choose another one with --port" in capsys.readouterr().err
    assert main(["web", "--port", "70000", "--no-browser"]) == 1
    assert "between 0 and 65535" in capsys.readouterr().err


def test_a_tiff_with_two_sizes_is_refused():
    # OpenCV would use the first size, so a small second one could hide a huge picture.
    entries = [(256, 30000), (257, 30000), (256, 10), (257, 10)]
    tags = b"".join(struct.pack("<HHII", tag, 4, 1, value) for tag, value in entries)
    tiff = b"II*\x00" + struct.pack("<IH", 8, len(entries)) + tags + bytes(4)
    with pytest.raises(ValueError, match="damaged"):
        image_size(tiff)


def test_a_program_that_sends_very_slowly_is_stopped(server, monkeypatch):
    monkeypatch.setattr(web, "_BODY_TIME", -1)
    with socket.create_connection(("127.0.0.1", server.port), timeout=10) as connection:
        connection.sendall(
            f"POST /api/preview HTTP/1.1\r\nHost: 127.0.0.1:{server.port}\r\n"
            "Content-Type: application/octet-stream\r\nContent-Length: 10\r\n\r\nab".encode()
        )
        assert b"408" in connection.recv(100)
