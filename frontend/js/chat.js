import { api, el, showError, stream } from "./api.js";
import { draftCard, loadDrafts } from "./approvals.js";
import { loadEntries, loadJobs } from "./dashboard.js";
import { fileList, upload } from "./files.js";
import { markdown } from "./markdown.js";

const messages = document.getElementById("messages");
const input = document.getElementById("input");
const form = document.getElementById("chat-form");

let sessionId = localStorage.getItem("sessionId") || crypto.randomUUID();
localStorage.setItem("sessionId", sessionId);

const picker = document.getElementById("file");
const chosen = document.getElementById("chosen");
let selected = [];

const scrollDown = () => (messages.scrollTop = messages.scrollHeight);
messages.addEventListener("grew", scrollDown);

const nearBottom = () => messages.scrollHeight - messages.scrollTop - messages.clientHeight < 120;

function add(role, text, files) {
  document.getElementById("welcome")?.remove();
  const node = el("div", undefined, `message ${role}`);
  node.append(markdown(text), fileList(files));
  messages.append(node);
  scrollDown();
  return node;
}

const STARTERS = [
  ["📋", "What do I need to do this week?"],
  ["❄️", "What is the status of the air conditioning repair?"],
  ["🤝", "Which suppliers still owe me something?"],
  ["✉️", "Draft a message to Apex."],
];

function welcome() {
  const box = el("div");
  box.id = "welcome";
  const hour = new Date().getHours();
  box.append(
    el("div", "✨", "spark"),
    el("h2", `Good ${hour < 12 ? "morning" : hour < 17 ? "afternoon" : "evening"}!`),
    el("p", "Tell me what happened, or ask what needs your attention.", "muted"),
  );
  const grid = el("div", undefined, "starters");
  for (const [icon, question] of STARTERS) {
    const button = el("button");
    button.type = "button";
    button.append(el("span", icon), el("span", question));
    button.onclick = () => {
      input.value = question;
      form.requestSubmit();
    };
    grid.append(button);
  }
  box.append(grid);
  messages.append(box);
}

function showChosen() {
  chosen.className = "files";
  chosen.replaceChildren(...selected.map((file, index) => {
    const remove = el("button", `${file.name} ✕`);
    remove.type = "button";
    remove.onclick = () => {
      selected.splice(index, 1);
      showChosen();
    };
    return remove;
  }));
}

picker.onchange = () => {
  selected.push(...picker.files);
  picker.value = "";
  showChosen();
};

let dispatch = Promise.resolve(); // keeps messages in the order they were typed

form.addEventListener("submit", (event) => {
  event.preventDefault();
  const text = input.value.trim();
  if (!text && !selected.length) return;
  const files = selected;
  const chat = sessionId;
  input.value = "";
  selected = [];
  showChosen();
  input.focus();
  const mine = add("human", text || `Attached: ${files.map((f) => f.name).join(", ")}`);
  const waiting = add("ai", "");
  const dots = el("div", undefined, "dots");
  dots.setAttribute("role", "status");
  dots.setAttribute("aria-label", "Replying");
  dots.append(el("i"), el("i"), el("i"));
  waiting.replaceChildren(dots); // stays until the reply's first words arrive

  const failed = (reason) => {
    waiting.classList.remove("writing");
    waiting.replaceChildren(markdown(typeof reason === "string" ? reason : "That didn't go through."));
    const retry = el("button", "Put it back in the box");
    retry.onclick = () => {
      input.value = text;
      selected = files;
      showChosen();
      mine.remove();
      waiting.remove();
    };
    waiting.append(retry);
  };

  const onEvent = (event) => {
    const follow = nearBottom(); // don't drag the reader down if they scrolled up
    if (event.type === "status") return;
    else if (event.type === "text") {
      waiting.classList.add("writing");
      waiting.replaceChildren(markdown(event.text));
    } else if (event.type === "error") failed(event.text);
    else {
      waiting.classList.remove("writing");
      waiting.replaceChildren(markdown(event.reply), fileList(files.length ? [] : event.files));
      if (event.draft) {
        const cards = [event.draft, ...(event.drafts || [])];
        waiting.after(...cards.map((d) => draftCard(d, loadDrafts)));
        loadDrafts();
      }
    }
    if (follow) scrollDown();
  };

  dispatch = dispatch.then(async () => {
    try {
      const uploaded = [];
      for (const file of files) uploaded.push(await upload(file));
      mine.append(fileList(uploaded));
      // not awaited: the server queues replies, so the next message can be sent right away
      let finished = false;
      const body = { session_id: chat, message: text, attachment_ids: uploaded.map((f) => f.id) };
      stream("/api/chat", body, (event) => {
        finished ||= event.type === "done" || event.type === "error";
        onEvent(event);
      }).then(() => finished || failed()).catch(failed);
    } catch {
      failed();
    }
  });
});

input.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    form.requestSubmit();
  }
});

const loaders = { jobs: loadJobs, approvals: loadDrafts, history: loadEntries };
document.querySelectorAll("nav button").forEach((tab) => {
  tab.onclick = () => {
    showError("");
    document.querySelectorAll("nav button, section").forEach((n) => n.classList.remove("active"));
    tab.classList.add("active");
    document.getElementById(tab.dataset.tab).classList.add("active");
    loaders[tab.dataset.tab]?.().catch(() => {});
  };
});

document.getElementById("new-chat").onclick = () => {
  sessionId = crypto.randomUUID();
  localStorage.setItem("sessionId", sessionId);
  messages.replaceChildren();
  welcome();
};

async function restore() {
  const [history, drafts] = await Promise.all([api(`/api/sessions/${sessionId}/messages`), loadDrafts()]);
  for (const message of history) {
    add(message.role, message.text, message.files);
    for (const id of [message.draft_id, ...(message.draft_ids || [])]) {
      const draft = drafts.find((d) => d.id === id);
      if (draft) messages.append(draftCard(draft, loadDrafts));
    }
  }
  if (!history.length) welcome();
  scrollDown();
}

restore().catch(() => welcome());
api("/api/today").then(({ today }) => {
  document.getElementById("today").textContent = new Date(`${today}T00:00`).toLocaleDateString("en-GB",
    { weekday: "short", day: "numeric", month: "short", year: "numeric" });
}).catch(() => {});
