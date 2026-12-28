// Tab 2: a picture without lens distortion, beside the original.
import { NO_CAMERA, getCamera, onCamera } from "./camera.js";
import {
  byId, clearPicture, dropArea, filePicker, newest, save, say, sayError, showPicture,
} from "./page.js";
import { getExample, getJson, sendPicture } from "./server.js";

const stage = byId("compare");
const before = stage.querySelector(".before");
const after = stage.querySelector(".after");
const divider = stage.querySelector(".divider");
const slider = byId("compare-slider");
const message = byId("correct-message");

let file = null;
let corrected = null;
const start = newest();

export function setUpCorrect() {
  filePicker(byId("choose-correct"), byId("correct-input"), ([chosen]) => use(chosen));
  dropArea(stage, ([chosen]) => use(chosen));
  byId("example-correct").addEventListener("click", useExample);
  byId("keep-all").addEventListener("change", correct);
  byId("save-corrected").addEventListener("click", () =>
    save(corrected, `${file.name.replace(/\.[^.]*$/, "")}_corrected.png`, "image/png"),
  );
  slider.addEventListener("input", moveDivider);
  stage.addEventListener("pointerdown", (event) => {
    if (slider.disabled) return;
    stage.setPointerCapture(event.pointerId);
    followPointer(event);
  });
  stage.addEventListener("pointermove", (event) => {
    if (stage.hasPointerCapture(event.pointerId)) followPointer(event);
  });
  onCamera(correct);
  moveDivider();
}

async function useExample() {
  try {
    const { picture } = await getJson("/api/examples");
    await use(await getExample(picture), true);
  } catch (error) {
    sayError(message, error);
  }
}

async function use(chosen, isExample = false) {
  file = chosen;
  byId("correct-name").textContent = file.name;
  byId("correct-example-note").hidden = !isExample;
  await correct();
}

async function correct() {
  if (!file) return;
  const isNewest = start();
  const camera = getCamera();
  corrected = null;
  after.hidden = divider.hidden = true;
  byId("save-corrected").disabled = slider.disabled = true;
  say(message, camera ? "Correcting" : NO_CAMERA, !camera);
  try {
    await showPicture(before, file);
    if (!isNewest()) return;
    before.hidden = false;
    stage.classList.remove("empty");
    if (!camera) return;
    const answer = await sendPicture("/api/undistort", file, {
      camera: JSON.stringify(camera),
      keep_all: byId("keep-all").checked ? "1" : "0",
    });
    const picture = await answer.blob();
    if (!isNewest()) return;
    await showPicture(after, picture);
    if (!isNewest()) return;
    corrected = picture;
    after.hidden = divider.hidden = false;
    byId("save-corrected").disabled = slider.disabled = false;
    say(message);
  } catch (error) {
    if (!isNewest()) return;
    if (!before.naturalWidth) {
      clearPicture(before);
      before.hidden = true;
      stage.classList.add("empty");
    }
    sayError(message, error);
  }
}

function followPointer(event) {
  const box = stage.getBoundingClientRect();
  slider.value = (100 * (event.clientX - box.left)) / box.width;
  moveDivider();
}

function moveDivider() {
  // The original is on the left of the line, like the words under the picture.
  after.style.clipPath = `inset(0 0 0 ${slider.value}%)`;
  divider.style.left = `${slider.value}%`;
}
