import { api, el } from "./api.js";

const cache = new Map();

// Fetched through api() so the API token is sent; <img src> could not do that.
function objectUrl(id) {
  if (!cache.has(id)) {
    cache.set(id, api(`/api/files/${id}`, { blob: true }).then((blob) => URL.createObjectURL(blob)));
  }
  return cache.get(id);
}

export async function upload(file) {
  const data = new FormData();
  data.append("file", file);
  return api("/api/resources", { method: "POST", body: data });
}

export function fileList(files = [], onRemove) {
  const box = el("div", undefined, "files");
  for (const file of files) {
    const item = el("div", undefined, "file");
    const link = el("a");
    link.target = "_blank";
    const isImage = file.type.startsWith("image/");
    objectUrl(file.id).then((url) => {
      link.href = url;
      if (isImage) {
        const image = el("img");
        image.alt = file.name;
        image.title = file.name;
        image.onload = () => box.dispatchEvent(new Event("grew", { bubbles: true }));
        image.src = url;
        link.replaceChildren(image);
      }
    }).catch(() => cache.delete(file.id));
    link.textContent = file.name;
    item.append(link);
    if (onRemove) {
      const remove = el("button", "Remove");
      remove.type = "button";
      remove.onclick = () => onRemove(file);
      item.append(remove);
    }
    box.append(item);
  }
  return box;
}
