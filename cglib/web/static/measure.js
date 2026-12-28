// Tab 3: distances between points on a flat surface.
import { NO_CAMERA, cameraSize, getCamera, onCamera } from "./camera.js";
import {
  byId, clearPicture, dropArea, fill, fillForNow, filePicker, make, newest, save, say, sayError, showPicture,
  values,
} from "./page.js";
import { getExample, getJson, sendJson, sendPicture } from "./server.js";

const stage = byId("ruler");
const canvas = stage.querySelector(".canvas");
const img = canvas.querySelector("img");
const svg = canvas.querySelector("svg");
const surfaceForm = byId("surface-form");
const lineForm = byId("line-form");

let boardPhoto = null; // the file with the board on the surface
let surface = null; // the position of the surface, from the server
let picture = null; // the file to measure in
let ownPicture = false; // false while the photo of the board is shown
let lines = []; // { points: [[x, y], [x, y]], distance }
let first = null; // the first point of the next line
let cross = [0, 0]; // moved with the arrow keys
let restoreBoard = null; // puts back the board size from before the examples
const startSurface = newest();
const startPicture = newest();

export function setUpMeasure() {
  filePicker(byId("choose-surface"), byId("surface-input"), ([file]) => useOwnSurface(file));
  filePicker(byId("choose-measure"), byId("measure-input"), ([file]) => usePicture(file));
  dropArea(stage, ([file]) => usePicture(file));
  byId("example-measure").addEventListener("click", useExamples);
  surfaceForm.addEventListener("submit", (event) => event.preventDefault());
  surfaceForm.addEventListener("change", findSurface);
  onCamera(() => {
    findSurface();
    checkSize();
  });

  svg.addEventListener("click", (event) => {
    if (event.detail === 0) return; // made by a keyboard or a screen reader
    const box = svg.getBoundingClientRect();
    place([
      ((event.clientX - box.left) / box.width) * img.naturalWidth - 0.5,
      ((event.clientY - box.top) / box.height) * img.naturalHeight - 0.5,
    ]);
  });
  svg.addEventListener("keydown", useKeyboard);
  svg.addEventListener("focus", draw);
  new ResizeObserver(draw).observe(svg);

  for (const button of document.querySelectorAll("[data-zoom]")) {
    button.addEventListener("click", () => setZoom(Number(button.dataset.zoom)));
  }
  lineForm.addEventListener("submit", (event) => {
    event.preventDefault();
    addTypedLine();
  });
  byId("remove-line").addEventListener("click", () => {
    if (first) first = null;
    else lines.pop();
    update();
  });
  byId("save-csv").addEventListener("click", saveCsv);
  update();
}

// The surface

/** The board of step 1 is usually the same one, so its size is filled in here too. */
export function suggestBoard(board) {
  if (!boardPhoto) fill(surfaceForm, board);
}

function useOwnSurface(file) {
  restoreBoard?.();
  restoreBoard = null;
  return useSurface(file);
}

function useSurface(file) {
  boardPhoto = file;
  byId("measure-example-note").hidden = true;
  return findSurface();
}

async function findSurface() {
  if (!boardPhoto) return;
  const isNewest = startSurface();
  const message = byId("surface-message");
  const camera = getCamera();
  const file = boardPhoto;
  surface = null;
  clearLines();
  byId("surface-name").textContent = file.name;
  if (!camera) return say(message, NO_CAMERA, true);
  say(message, "Looking for the board");
  try {
    const board = values(surfaceForm);
    const { columns, rows } = board;
    const found = await (await sendPicture("/api/detect", file, { columns, rows })).json();
    if (found.width !== camera.width || found.height !== camera.height) {
      throw new Error(wrongSize(found.width, found.height, camera));
    }
    if (!found.corners) {
      throw new Error("Board not found. Check the number of corners, and that the whole board is visible.");
    }
    const position = await sendJson("/api/surface", { camera, board, corners: found.corners });
    if (!isNewest()) return;
    surface = position;
    say(message, "Surface found.");
    say(byId("line-message"));
    if (!ownPicture) await showInStage(file);
  } catch (error) {
    if (isNewest()) sayError(message, error);
  }
  if (isNewest()) update();
}

const wrongSize = (width, height, camera) =>
  `This picture is ${width} x ${height} pixels, but the camera is for ${cameraSize(camera)}. Use a picture from the same camera.`;

// The picture

async function usePicture(file) {
  ownPicture = true;
  byId("measure-example-note").hidden = true;
  await showInStage(file);
}

async function showInStage(file) {
  const isNewest = startPicture();
  const message = byId("measure-message");
  picture = null;
  clearLines();
  say(message);
  byId("measure-name").textContent = ownPicture ? file.name : `${file.name}, the photo of the board`;
  try {
    await showPicture(img, file);
    if (!isNewest()) return;
    picture = file;
    cross = [Math.round(img.naturalWidth / 2), Math.round(img.naturalHeight / 2)];
    svg.setAttribute("viewBox", `-0.5 -0.5 ${img.naturalWidth} ${img.naturalHeight}`);
    checkSize();
  } catch (error) {
    if (!isNewest()) return;
    clearPicture(img);
    sayError(message, error);
  }
  canvas.hidden = !picture;
  stage.classList.toggle("empty", !picture);
  update();
}

const sizeIsRight = () => {
  const camera = getCamera();
  return camera?.width === img.naturalWidth && camera?.height === img.naturalHeight;
};

function checkSize() {
  const camera = getCamera();
  if (!picture || !camera) return;
  if (sizeIsRight()) say(byId("measure-message"));
  else {
    const text = wrongSize(img.naturalWidth, img.naturalHeight, camera);
    say(byId("measure-message"), text, true);
  }
}

async function useExamples() {
  const button = byId("example-measure");
  button.disabled = true;
  say(byId("surface-message"), "Drawing the pictures");
  try {
    const examples = await getJson("/api/examples");
    const [board, table] = [
      await getExample(examples.board_picture),
      await getExample(examples.picture),
    ];
    restoreBoard?.();
    restoreBoard = fillForNow(surfaceForm, examples.board);
    await usePicture(table);
    await useSurface(board);
    const note = byId("measure-example-note");
    note.textContent =
      "These pictures are artificial. CGLib drew them, no camera took them. " +
      `The true size of the white plate is ${examples.plate.join(" x ")} mm. ` +
      `The lines on the table are ${examples.table_lines} mm apart.`;
    note.hidden = false;
  } catch (error) {
    sayError(byId("surface-message"), error);
  }
  button.disabled = false;
}

// The lines

const ready = () => Boolean(surface && picture && sizeIsRight());

function place(point) {
  const inside = [
    Math.min(Math.max(point[0], -0.5), img.naturalWidth - 0.5),
    Math.min(Math.max(point[1], -0.5), img.naturalHeight - 0.5),
  ];
  if (!ready()) return say(byId("line-message"), nextStep(), true);
  say(byId("line-message"));
  cross = inside.map(Math.round);
  if (first) {
    const points = [first, inside];
    first = null;
    addLine(points);
  } else {
    first = inside;
  }
  update();
}

async function addLine(points) {
  const [usedSurface, usedPicture] = [surface, picture];
  try {
    const { distance } = await sendJson("/api/measure", {
      camera: getCamera(),
      surface,
      line: points,
    });
    // The picture can change while the server measures.
    if (surface !== usedSurface || picture !== usedPicture) return;
    lines.push({ points, distance });
    say(byId("line-message"));
  } catch (error) {
    sayError(byId("line-message"), error);
  }
  update();
}

function addTypedLine() {
  const message = byId("line-message");
  if (!ready()) return say(message, nextStep(), true);
  const { x1, y1, x2, y2 } = values(lineForm);
  const typed = [x1, y1, x2, y2].map((text) => (text ? Number(text) : NaN));
  if (!typed.every(Number.isFinite)) return say(message, "Type four numbers, in pixels.", true);
  addLine([typed.slice(0, 2), typed.slice(2)]);
}

function useKeyboard(event) {
  const steps = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };
  const step = steps[event.key];
  if (step) {
    const pixels = event.shiftKey ? 10 : 1;
    cross = [
      Math.min(Math.max(cross[0] + pixels * step[0], 0), img.naturalWidth - 1),
      Math.min(Math.max(cross[1] + pixels * step[1], 0), img.naturalHeight - 1),
    ];
    draw();
    svg.querySelector(".cross").scrollIntoView({ block: "nearest", inline: "nearest" });
  } else if (event.key === "Enter" || event.key === " ") {
    place(cross);
  } else if (event.key === "Escape") {
    first = null;
    update();
  } else {
    return;
  }
  event.preventDefault();
}

function clearLines() {
  if (lines.length) say(byId("line-message"), "The lines were removed, because the picture or the surface changed.");
  lines = [];
  first = null;
  update();
}

function saveCsv() {
  const rows = lines.map(({ points, distance }, index) =>
    [index + 1, ...points.flat().map((value) => value.toFixed(1)), distance.toFixed(2)].join(","),
  );
  save(["line,x1,y1,x2,y2,distance_mm", ...rows, ""].join("\r\n"), "distances.csv", "text/csv");
}

// Drawing

function nextStep() {
  if (!getCamera()) return NO_CAMERA;
  if (!surface) return "First add the photo of the board.";
  if (!picture || !sizeIsRight()) return "Choose a picture to measure.";
  return first ? "Now click the second point." : "Click the first point of a line.";
}

function update() {
  byId("next-step").textContent = nextStep();
  byId("no-lines").hidden = lines.length > 0;
  byId("lines").replaceChildren(
    ...lines.map(({ distance }, index) =>
      make(
        "li",
        {},
        make("span", { textContent: `Line ${index + 1}` }),
        make("strong", { textContent: `${distance.toFixed(1)} mm` }),
      ),
    ),
  );
  byId("remove-line").disabled = !lines.length && !first;
  byId("save-csv").disabled = !lines.length;
  draw();
}

function shape(tag, attributes, text = "") {
  const element = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [name, value] of Object.entries(attributes)) element.setAttribute(name, value);
  element.textContent = text;
  return element;
}

function draw() {
  if (!picture || !svg.clientWidth) return;
  const unit = img.naturalWidth / svg.clientWidth; // image pixels in one screen pixel
  const point = ([x, y]) => shape("circle", { cx: x, cy: y, r: 6 * unit, "stroke-width": 2 * unit });
  const shapes = lines.flatMap(({ points: [a, b] }) => [
    shape("line", { x1: a[0], y1: a[1], x2: b[0], y2: b[1], "stroke-width": 2.5 * unit }),
    point(a),
    point(b),
  ]);
  shapes.push(...lines.flatMap((line) => label(line, unit)));
  if (first) shapes.push(point(first));
  const [x, y] = cross;
  const arm = 14 * unit;
  const path = `M${x - arm} ${y}H${x + arm}M${x} ${y - arm}V${y + arm}`;
  shapes.push(shape("path", { class: "cross", d: path, "stroke-width": 1.5 * unit }));
  svg.replaceChildren(...shapes);
}

/** The distance beside the middle of a line, but always inside the picture. */
function label({ points: [a, b], distance }, unit) {
  const text = `${distance.toFixed(1)} mm`;
  const [width, height] = [(text.length * 9 + 14) * unit, 28 * unit];
  const within = (value, limit, half) => Math.min(Math.max(value, half), limit - half);
  // Away from the line at a right angle, down or to the right, so that it does not hide a point.
  const length = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1;
  let [right, down] = [(a[1] - b[1]) / length, (b[0] - a[0]) / length];
  if (down < 0 || (down === 0 && right < 0)) [right, down] = [-right, -down];
  const away = (Math.abs(right) * width + down * height) / 2 + 10 * unit;
  const x = within((a[0] + b[0]) / 2 + right * away, img.naturalWidth, width / 2);
  const y = within((a[1] + b[1]) / 2 + down * away, img.naturalHeight, height / 2);
  return [
    shape("rect", {
      class: "label-box", x: x - width / 2, y: y - height / 2, width, height, rx: 4 * unit,
    }),
    shape("text", { x, y: y + 5.5 * unit, "font-size": 16 * unit }, text),
  ];
}

function setZoom(zoom) {
  // Keep the middle of the visible part in the middle.
  const middle = [
    (stage.scrollLeft + stage.clientWidth / 2) / canvas.offsetWidth,
    (stage.scrollTop + stage.clientHeight / 2) / canvas.offsetHeight,
  ];
  canvas.style.width = `${100 * zoom}%`;
  stage.scrollLeft = middle[0] * canvas.offsetWidth - stage.clientWidth / 2;
  stage.scrollTop = middle[1] * canvas.offsetHeight - stage.clientHeight / 2;
  for (const button of document.querySelectorAll("[data-zoom]")) {
    button.setAttribute("aria-pressed", String(Number(button.dataset.zoom) === zoom));
  }
}
