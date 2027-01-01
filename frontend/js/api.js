export function showError(message) {
  const box = document.getElementById("error");
  box.textContent = message;
  box.hidden = !message;
}

async function request(path, options = {}) {
  const headers = { ...options.headers };
  const token = sessionStorage.getItem("apiToken");
  if (token) headers["X-API-Token"] = token;
  if (options.json) {
    headers["Content-Type"] = "application/json";
    options = { method: "POST", ...options, body: JSON.stringify(options.json) };
  }
  let response;
  try {
    response = await fetch(path, { ...options, headers });
  } catch {
    showError("Can't reach the backend. Is it running?");
    throw new Error("network");
  }
  if (response.status === 401) {
    const entered = prompt("API token");
    if (entered) {
      sessionStorage.setItem("apiToken", entered);
      return request(path, options);
    }
  }
  if (!response.ok) {
    const detail = (await response.json().catch(() => ({}))).detail;
    showError(typeof detail === "string" ? detail : `Request failed (${response.status})`);
    throw new Error("http");
  }
  showError("");
  return response;
}

export async function api(path, options = {}) {
  const response = await request(path, options);
  return options.blob ? response.blob() : response.json();
}

// Reads one JSON event per line while the server is still writing.
export async function stream(path, json, onEvent) {
  const response = await request(path, { json });
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) return;
    const lines = (buffer + value).split("\n");
    buffer = lines.pop();
    lines.filter(Boolean).forEach((line) => onEvent(JSON.parse(line)));
  }
}

// All user and log content goes through textContent, never innerHTML.
export function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}
