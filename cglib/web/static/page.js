// Small helpers for the page. Text from files is always set as text, never as HTML.
import { sendPicture } from "./server.js";

export const byId = (id) => document.getElementById(id);

export function make(tag, properties = {}, ...children) {
  const element = Object.assign(document.createElement(tag), properties);
  element.append(...children);
  return element;
}

export function say(element, text = "", isError = false) {
  element.textContent = text;
  element.classList.toggle("error", isError);
}

export const sayError = (element, error) => say(element, error.message, true);

/** Values of the number inputs of a form, by name. A decimal comma becomes a point. */
export const values = (form) =>
  Object.fromEntries(
    [...form.elements]
      .filter((input) => input.name)
      .map((input) => [input.name, input.value.trim().replace(",", ".")]),
  );

export function fill(form, data) {
  for (const [name, value] of Object.entries(data)) form.elements[name].value = value;
}

/** A button that opens the file window of a hidden input. */
export function filePicker(button, input, onFiles) {
  button.addEventListener("click", () => input.click());
  input.addEventListener("change", () => {
    const files = [...input.files];
    input.value = ""; // so the same file can be chosen again
    if (files.length) onFiles(files);
  });
}

export function dropArea(element, onFiles) {
  element.addEventListener("dragover", () => element.classList.add("dragging"));
  element.addEventListener("dragleave", () => element.classList.remove("dragging"));
  element.addEventListener("drop", (event) => {
    element.classList.remove("dragging");
    const files = [...event.dataTransfer.files];
    if (files.length) onFiles(files);
  });
}

export function save(content, name, type) {
  const url = URL.createObjectURL(new Blob([content], { type }));
  make("a", { href: url, download: name }).click();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

const forget = (img) => {
  if (img.src.startsWith("blob:")) URL.revokeObjectURL(img.src);
};

export function clearPicture(img) {
  forget(img);
  img.removeAttribute("src");
}

// Browsers and OpenCV do not turn these the same way when a file asks for a rotation. The page must
// show the same pixels that are measured.
async function needsConversion(file) {
  const start = new TextDecoder("latin1").decode(await file.slice(0, 12).arrayBuffer());
  return start.startsWith("II*") || start.startsWith("MM") || start.endsWith("WEBP");
}

/** Fill a form with example values. Gives a function that puts the old ones back, if unchanged. */
export function fillForNow(form, example) {
  const before = values(form);
  fill(form, example);
  const filled = JSON.stringify(values(form));
  return () => {
    if (JSON.stringify(values(form)) === filled) fill(form, before);
  };
}

/** Show a picture file. Formats that the browser cannot show are converted first. */
export async function showPicture(img, file) {
  const load = async (blob) => {
    forget(img);
    img.src = URL.createObjectURL(blob);
    await img.decode();
  };
  try {
    if (await needsConversion(file)) throw new Error("converted");
    await load(file);
  } catch {
    await load(await (await sendPicture("/api/preview", file)).blob());
  }
}

/** Gives a function that tells whether the last start is still the newest one. */
export function newest() {
  let count = 0;
  return () => {
    const mine = ++count;
    return () => mine === count;
  };
}
