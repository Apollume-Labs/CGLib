// The camera that the tabs share: just calibrated, or read from a file.
import { byId, filePicker, say, sayError } from "./page.js";
import { sendJson } from "./server.js";

let current = null; // { camera, name }
const listeners = [];

export const getCamera = () => current?.camera ?? null;

export function setCamera(camera, name) {
  current = { camera, name };
  for (const listener of listeners) listener();
}

export const onCamera = (listener) => listeners.push(listener);

export const cameraSize = (camera) => `${camera.width} x ${camera.height}`;

export const NO_CAMERA = "First calibrate the camera, or use a camera file.";

export function setUpCameras() {
  for (const place of document.querySelectorAll("[data-camera]")) {
    place.append(byId("camera-template").content.cloneNode(true));
    const message = place.querySelector(".message");
    const button = place.querySelector("button");
    filePicker(button, place.querySelector("input"), async ([file]) => {
      say(message);
      try {
        let data;
        try {
          data = JSON.parse(await file.text());
        } catch {
          throw new Error("This is not a camera file. Choose the camera.json that CGLib saved.");
        }
        setCamera((await sendJson("/api/camera", data)).camera, file.name);
      } catch (error) {
        sayError(message, error);
      }
    });
    const update = () => {
      say(message);
      place.querySelector("[data-name]").textContent = current
        ? `${current.name}, ${cameraSize(current.camera)}`
        : "No camera yet. Calibrate it in step 1, or use a camera file.";
      button.textContent = current ? "Use another camera file" : "Use a camera file";
    };
    onCamera(update);
    update();
  }
}
