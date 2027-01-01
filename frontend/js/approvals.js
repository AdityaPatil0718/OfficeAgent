import { api, el } from "./api.js";
import { fileList, upload } from "./files.js";
import { markdown } from "./markdown.js";

export function draftCard(draft, onDone) {
  const card = el("div", undefined, "card");
  const render = (current) => {
    const pending = ["pending", "awaiting_approval"].includes(current.status);
    const save = async (ids) => {
      const updated = await api(`/api/approvals/${current.id}/attachments`, {
        method: "PUT", json: { attachment_ids: ids },
      });
      render(updated);
    };
    const ids = (current.files || []).map((f) => f.id);
    card.replaceChildren(
      el("strong", `To: ${current.to} — ${current.subject}`),
      markdown(current.body),
      fileList(current.files, pending ? (f) => save(ids.filter((i) => i !== f.id)).catch(() => {}) : null),
    );
    if (!pending) {
      card.append(el("div", current.status.replace("_", " "), "muted"));
      if (current.status === "rejected") card.append(reviseOptions(current));
      return;
    }
    const row = el("div", undefined, "row");
    const picker = el("input");
    picker.type = "file";
    picker.multiple = true;
    picker.accept = ".pdf,.png,.jpg,.jpeg,.txt";
    picker.hidden = true;
    const add = el("label", "Add attachment", "button");
    add.append(picker);
    picker.onchange = async () => {
      row.querySelectorAll("button").forEach((b) => (b.disabled = true));
      try {
        const added = [];
        for (const file of picker.files) added.push((await upload(file)).id);
        await save([...ids, ...added]);
      } catch {
        render(current);
      }
    };
    const decide = async (approve) => {
      row.querySelectorAll("button").forEach((b) => (b.disabled = true));
      try {
        const result = await api(`/api/approvals/${current.id}`, {
          json: { approve, content_hash: current.content_hash },
        });
        render({ ...current, status: result.status });
        onDone?.();
      } catch {
        row.querySelectorAll("button").forEach((b) => (b.disabled = false));
      }
    };
    const yes = el("button", "Approve (simulated send)", "primary");
    const no = el("button", "Reject");
    yes.onclick = () => decide(true);
    no.onclick = () => decide(false);
    row.append(yes, no, add);
    card.append(row, el("div", "Awaiting approval. Nothing has been sent.", "muted"));
    if (current.flagged?.length)
      card.append(el("div", `⚠️ Check these numbers, they aren't from your records: ${current.flagged.join(", ")}`, "muted"));
  };
  const reviseOptions = (current) => {
    const row = el("div", undefined, "row");
    const rewrite = el("button", "↻ Rewrite it", "primary");
    const edit = el("button", "✏️ Edit it");
    const revise = async (button, label, changes) => {
      const buttons = card.querySelectorAll("button");
      const original = button.textContent;
      buttons.forEach((b) => (b.disabled = true));
      button.textContent = label;
      try {
        render(await api(`/api/approvals/${current.id}/revise`, { json: changes }));
        onDone?.();
      } catch {
        buttons.forEach((b) => (b.disabled = false));
        button.textContent = original;
      }
    };
    rewrite.onclick = () => revise(rewrite, "Rewriting…", {});
    edit.onclick = () => {
      const form = el("form", undefined, "edit");
      const subject = el("input");
      subject.value = current.subject;
      subject.setAttribute("aria-label", "Subject");
      const body = el("textarea");
      body.value = current.body;
      body.rows = 6;
      body.required = true;
      body.setAttribute("aria-label", "Message");
      const save = el("button", "Update draft", "primary");
      const cancel = el("button", "Cancel");
      cancel.type = "button";
      cancel.onclick = () => render(current);
      const actions = el("div", undefined, "row");
      actions.append(save, cancel);
      form.append(subject, body, actions);
      form.onsubmit = (event) => {
        event.preventDefault();
        revise(save, "Updating…", { subject: subject.value, body: body.value });
      };
      row.replaceWith(form);
      body.focus();
    };
    row.append(rewrite, edit);
    return row;
  };
  render(draft);
  return card;
}

export async function loadDrafts() {
  const drafts = await api("/api/approvals");
  const pending = drafts.filter((d) => d.status === "pending").length;
  document.getElementById("pending-count").textContent = pending ? `(${pending})` : "";
  document.getElementById("drafts").replaceChildren(
    ...(drafts.length ? drafts.map((d) => draftCard(d, loadDrafts)) : [el("p", "No drafts yet.", "muted")]),
  );
  return drafts;
}
