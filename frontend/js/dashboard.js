import { api, el } from "./api.js";
import { fileList } from "./files.js";

function card(title, detail) {
  const node = el("div", undefined, "card");
  node.append(el("strong", title), el("div", detail, "muted"));
  return node;
}

function fill(id, nodes, empty) {
  document.getElementById(id).replaceChildren(...(nodes.length ? nodes : [el("p", empty, "muted")]));
}

export async function loadJobs() {
  const [jobs, actions] = await Promise.all([api("/api/jobs"), api("/api/actions")]);
  fill("actions", actions.map((a) => card(
    `${a.owner === "me" ? "You" : a.supplier || "Supplier"}: ${a.action}`,
    [a.job, a.due_date && `due ${a.due_date}${a.overdue ? " (overdue)" : ""}`, `[${a.source}]`]
      .filter(Boolean).join(" · "))), "Nothing outstanding.");
  fill("job-list", jobs.map((j) => card(
    `${j.title} — ${j.status.replace("_", " ")}`,
    [j.supplier, j.scheduled_date && `scheduled ${j.scheduled_date}`, j.access_time && `access ${j.access_time}`,
      j.reason, `history: ${j.history.join(", ")}`].filter(Boolean).join(" · "))), "No jobs yet.");
}

export async function loadEntries() {
  const entries = await api("/api/entries");
  fill("entries", entries.reverse().map((e) => {
    const node = card(`[${e.code}] ${new Date(e.date).toLocaleString()} · ${e.author}`,
      e.status === "processed" ? "" : e.status.replace("_", " "));
    node.append(el("div", e.text), fileList(e.files));
    if (e.status !== "processed") {
      const retry = el("button", "Process again");
      retry.onclick = async () => {
        retry.disabled = true;
        try {
          let result = await api(`/api/entries/${e.id}/reprocess`, { method: "POST" });
          while (result.status === "needs_clarification") {
            const supplier = prompt(`Which supplier is "${result.ambiguous_name}"? ${result.options.join(" / ")}`);
            if (!result.options.includes(supplier)) break;
            result = await api(`/api/entries/${e.id}/reprocess`, {
              json: { ambiguous_name: result.ambiguous_name, supplier },
            });
          }
          await loadEntries();
        } catch {
          retry.disabled = false;
        }
      };
      node.append(retry);
    }
    return node;
  }), "No entries yet.");
}
