// Tab 1: photos of the board become a camera file.
import { cameraSize, setCamera } from "./camera.js";
import { suggestBoard } from "./measure.js";
import {
  byId, clearPicture, dropArea, fillForNow, filePicker, make, save, say, sayError, showPicture, values,
} from "./page.js";
import { getExample, getJson, sendJson, sendPicture } from "./server.js";

const MAX_PHOTOS = 100;
const MIN_PHOTOS = 4;

// Each photo: { file, item, status, found, foundFor, error }
//   found: answer of the server with the size and the corners.
//   foundFor: the board size it was searched with, to search again only when that changes.
let photos = [];
let busy = false;
let result = null;
let restoreBoard = null; // puts back the board size from before the examples

const boardForm = byId("board-form");
const message = byId("photo-message");

export function setUpCalibrate() {
  filePicker(byId("choose-photos"), byId("photo-input"), addOwnPhotos);
  dropArea(byId("photo-drop"), (files) => busy || addOwnPhotos(files));
  byId("example-photos").addEventListener("click", useExamples);
  byId("remove-photos").addEventListener("click", removeAll);
  byId("save-board").addEventListener("click", saveBoard);
  byId("save-camera").addEventListener("click", () =>
    save(`${JSON.stringify(result.camera, null, 2)}\n`, "camera.json", "application/json"),
  );
  boardForm.addEventListener("submit", (event) => {
    event.preventDefault();
    run();
  });
  boardForm.addEventListener("input", () => {
    say(byId("board-message"));
    forgetResult();
    suggestBoard(values(boardForm));
  });
}

async function saveBoard() {
  const place = byId("board-message");
  const { columns, rows, square } = values(boardForm);
  try {
    const board = await getJson("/api/board", { columns, rows, square });
    save(board.svg, `board_${columns}x${rows}_${square}mm.svg`, "image/svg+xml");
    say(place, `${board.note} Print it at 100% (actual size), then check the line with a ruler.`);
  } catch (error) {
    sayError(place, error);
  }
}

function addOwnPhotos(files) {
  if (!byId("example-note").hidden) removeAll();
  addPhotos(files);
}

function addPhotos(files) {
  say(message);
  forgetResult();
  const known = new Set(photos.map(({ file }) => fileKey(file)));
  const added = files.filter((file) => !known.has(fileKey(file)));
  if (photos.length + added.length > MAX_PHOTOS) {
    say(message, `Use at most ${MAX_PHOTOS} photos. The others were not added.`, true);
    added.length = MAX_PHOTOS - photos.length;
  }
  for (const file of added) {
    const photo = { file, status: make("span", { className: "status" }) };
    const img = make("img", { alt: "" });
    const remove = make("button", { type: "button", textContent: "×", title: "Remove" });
    remove.setAttribute("aria-label", `Remove ${file.name}`);
    remove.addEventListener("click", () => removePhoto(photo));
    photo.item = make(
      "li",
      {},
      make("div", { className: "frame" }, img, remove),
      make(
        "div",
        { className: "caption" },
        make("span", { textContent: file.name, title: file.name }),
        photo.status,
      ),
    );
    photos.push(photo);
    byId("photos").append(photo.item);
    // When the picture cannot be read, the search for the board gives the reason.
    showPicture(img, file).catch(() => clearPicture(img));
  }
  update();
}

const fileKey = (file) => `${file.name}/${file.size}/${file.lastModified}`;

function removePhoto(photo) {
  const next = (photo.item.nextElementSibling ?? photo.item.previousElementSibling)
    ?.querySelector("button");
  clearPicture(photo.item.querySelector("img"));
  photo.item.remove();
  photos = photos.filter((other) => other !== photo);
  if (!photos.length) byId("example-note").hidden = true;
  forgetResult();
  update();
  (next ?? byId("choose-photos")).focus();
}

function removeAll() {
  for (const { item } of photos) clearPicture(item.querySelector("img"));
  photos = [];
  byId("photos").replaceChildren();
  byId("example-note").hidden = true;
  if (restoreBoard) {
    restoreBoard();
    restoreBoard = null;
    suggestBoard(values(boardForm));
  }
  say(message);
  forgetResult();
  update();
}

async function useExamples() {
  removeAll();
  setBusy(true);
  try {
    const examples = await getJson("/api/examples");
    restoreBoard = fillForNow(boardForm, examples.board);
    suggestBoard(examples.board);
    say(byId("board-message"));
    byId("example-note").hidden = false;
    for (const [index, name] of examples.photos.entries()) {
      progress(`Drawing photo ${index + 1} of ${examples.photos.length}`, index, examples.photos.length);
      addPhotos([await getExample(name)]);
    }
  } catch (error) {
    sayError(message, error);
  }
  setBusy(false);
}

async function run() {
  const button = document.activeElement;
  say(message);
  forgetResult();
  setBusy(true);
  try {
    await calibrate(values(boardForm));
  } catch (error) {
    sayError(message, error);
  }
  setBusy(false);
  // The button could not keep the focus while it was disabled.
  if (document.activeElement === document.body) button.focus();
}

async function calibrate(board) {
  await findBoards(board);
  const found = photos.filter((photo) => photo.found?.corners);
  if (!found.length) {
    throw new Error(
      photos.every((photo) => photo.error)
        ? photos[0].error
        : "The board was not found in any photo. Check the number of inner corners, and that the whole board is visible.",
    );
  }
  const size = mostFrequent(found.map(({ found: { width, height } }) => `${width} x ${height}`));
  const used = found.filter((photo) => `${photo.found.width} x ${photo.found.height}` === size);
  for (const photo of found) {
    if (!used.includes(photo)) {
      setStatus(photo, `Not used, ${photo.found.width} x ${photo.found.height}`, true);
    }
  }
  if (used.length < MIN_PHOTOS) {
    throw new Error(
      `At least ${MIN_PHOTOS} photos of the same size must show the whole board. Now there are ${used.length}.`,
    );
  }
  progress("Computing the camera");
  result = await sendJson("/api/calibrate", {
    board,
    width: used[0].found.width,
    height: used[0].found.height,
    views: used.map((photo) => photo.found.corners),
  });
  used.forEach((photo, index) => {
    const error = result.view_errors[index];
    setStatus(photo, `${error.toFixed(2)} px`, error >= 0.5 && error > 2 * result.error);
  });
  showResult(used.length);
  // On a small screen the result is far below the photos.
  say(message, `Done. The average error is ${result.error.toFixed(2)} px.`);
  setCamera(
    result.camera,
    byId("example-note").hidden ? "Calibrated in step 1" : "Example camera from step 1",
  );
}

/** Look for the board in each photo. Two at a time, like the server. */
async function findBoards({ columns, rows }) {
  const key = `${columns} x ${rows}`;
  const waiting = photos.filter((photo) => photo.foundFor !== key || photo.error);
  for (const photo of waiting) setStatus(photo, "Waiting");
  for (const photo of photos.filter((photo) => !waiting.includes(photo))) showFound(photo);
  const total = waiting.length;
  let done = 0;
  progress(`Looking for the board: 0 of ${total}`, 0, total);
  const work = async () => {
    for (let photo = waiting.shift(); photo; photo = waiting.shift()) {
      photo.found = null;
      photo.error = null;
      photo.foundFor = key;
      try {
        photo.found = await (await sendPicture("/api/detect", photo.file, { columns, rows })).json();
      } catch (error) {
        photo.error = error.message;
      }
      showFound(photo);
      done += 1;
      progress(`Looking for the board: ${done} of ${total}`, done, total);
    }
  };
  await Promise.all([work(), work()]);
}

function showFound(photo) {
  if (photo.error) setStatus(photo, photo.error, true);
  else if (photo.found.corners) setStatus(photo, "Board found");
  else setStatus(photo, "Board not found", true);
}

function setStatus(photo, text, isBad = false) {
  photo.status.textContent = text;
  photo.status.classList.toggle("bad", isBad);
}

function mostFrequent(items) {
  const counts = new Map();
  for (const item of items) counts.set(item, (counts.get(item) ?? 0) + 1);
  return [...counts].reduce((best, entry) => (entry[1] > best[1] ? entry : best))[0];
}

function showResult(usedCount) {
  byId("error").textContent = `${result.error.toFixed(2)} px`;
  byId("verdict").textContent = result.verdict;

  const { width, height } = result.camera;
  const most = Math.max(...result.coverage.flat());
  byId("coverage").replaceChildren(
    ...result.coverage.flat().map((count) => {
      const cell = make("div", { title: `${count} corners` });
      cell.style.aspectRatio = `${width / 8} / ${height / 6}`;
      if (count === 0) cell.className = "unseen";
      else {
        const level = Math.round(90 + 145 * Math.sqrt(count / most));
        cell.style.background = `rgb(${level} ${level} ${level})`;
      }
      return cell;
    }),
  );
  const share = Math.round(100 * result.uncovered);
  byId("coverage").setAttribute("aria-label", `${share}% of the picture has no board corner.`);
  byId("coverage-text").textContent = coverageText(share);

  const facts = [
    ["Photos used", `${usedCount} of ${photos.length}`],
    ["Image size", cameraSize(result.camera)],
    ["Field of view", result.field_of_view.map((angle) => `${Math.round(angle)}°`).join(" x ")],
  ];
  byId("facts").replaceChildren(
    ...facts.flatMap(([name, value]) => [
      make("dt", { textContent: name }),
      make("dd", { textContent: value }),
    ]),
  );
  byId("no-result").hidden = true;
  byId("result").hidden = false;
}

function coverageText(share) {
  if (!result.uncovered) return "The board was seen in every part of the picture.";
  const advice = "Orange areas have no board corner. Take a photo with the board there.";
  if (!result.large_gap) return advice;
  return `${advice} They are ${share}% of the picture, and the camera is less accurate there, even when the error is low.`;
}

/** The result no longer belongs to the photos or the board on the page. */
function forgetResult() {
  if (!result) return;
  result = null;
  say(message);
  byId("result").hidden = true;
  byId("no-result").hidden = false;
  for (const photo of photos) if (photo.found) showFound(photo);
}

function progress(text, done, total) {
  const bar = byId("photo-progress").querySelector("progress");
  byId("photo-progress").querySelector("span").textContent = text;
  if (total) {
    bar.max = total;
    bar.value = done;
  } else {
    bar.removeAttribute("value");
  }
}

function setBusy(value) {
  busy = value;
  byId("photo-progress").hidden = !busy;
  update();
}

function update() {
  byId("run-calibration").disabled = busy || !photos.length;
  byId("remove-photos").hidden = !photos.length;
  for (const id of ["remove-photos", "choose-photos", "example-photos"]) byId(id).disabled = busy;
  for (const button of byId("photos").querySelectorAll("button")) button.disabled = busy;
  for (const input of boardForm.elements) input.disabled = busy;
}
