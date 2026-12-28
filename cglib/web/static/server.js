// Requests to the CGLib server on this computer.

const MAX_FILE = 100_000_000; // the same limit as in server.py

async function request(path, options) {
  let response;
  try {
    response = await fetch(path, options);
  } catch {
    throw new Error("CGLib does not answer. Check that `cglib web` still runs in the terminal.");
  }
  if (response.ok) return response;
  const answer = await response.json().catch(() => null);
  throw new Error(answer?.error ?? `CGLib answered with the error ${response.status}.`);
}

function address(path, values) {
  return values ? `${path}?${new URLSearchParams(values)}` : path;
}

export async function getJson(path, values) {
  return (await request(address(path, values))).json();
}

export async function getExample(name) {
  const picture = await (await request(address("/api/example", { name }))).blob();
  return new File([picture], name, { type: "image/png" });
}

export async function sendJson(path, value) {
  const response = await request(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(value),
  });
  return response.json();
}

export async function sendPicture(path, file, values) {
  if (file.size > MAX_FILE) throw new Error("This file is too large, the limit is 100 MB.");
  return request(address(path, values), {
    method: "POST",
    headers: { "Content-Type": "application/octet-stream" },
    body: file,
  });
}
