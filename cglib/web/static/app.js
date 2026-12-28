// Starts the three tabs and shows the one named in the address: #calibrate, #correct, #measure.
import { setUpCalibrate } from "./calibrate.js";
import { setUpCameras } from "./camera.js";
import { setUpCorrect } from "./correct.js";
import { setUpMeasure } from "./measure.js";

const tabs = [...document.querySelectorAll("main")];
const links = [...document.querySelectorAll("nav a")];

function show() {
  const name = location.hash.slice(1);
  const current = tabs.find((tab) => tab.id === name) ?? tabs[0];
  for (const tab of tabs) tab.hidden = tab !== current;
  for (const link of links) {
    if (link.hash === `#${current.id}`) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  document.title = `${current.querySelector("h1").textContent} - CGLib`;
  scrollTo(0, 0);
}

// A file dropped beside a drop area must not replace this page.
for (const type of ["dragover", "drop"]) addEventListener(type, (event) => event.preventDefault());

setUpCameras();
setUpCalibrate();
setUpCorrect();
setUpMeasure();
addEventListener("hashchange", show);
show();
