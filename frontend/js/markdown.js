// Small, safe Markdown renderer: builds DOM nodes, never parses HTML from the text.
// [E4] or [E1, E4] become small source tags
function cite(parent, text) {
  text.split(/(\[E\d+(?:,\s*E\d+)*\])/).forEach((part, i) => {
    if (i % 2 === 0) return parent.append(part);
    for (const code of part.match(/E\d+/g)) {
      const tag = document.createElement("span");
      tag.className = "source";
      tag.textContent = code;
      tag.title = `From log entry ${code}`;
      parent.append(tag);
    }
  });
}

function inline(parent, text) {
  text.split(/(\*\*[^*]+\*\*|`[^`]+`|\*[^*\s][^*]*\*)/).forEach((part) => {
    if (!part) return;
    const [tag, trim] = part.startsWith("**") && part.length > 4 ? ["strong", 2]
      : part.startsWith("`") && part.length > 2 ? ["code", 1]
      : part.startsWith("*") && part.endsWith("*") && part.length > 2 ? ["em", 1] : [null, 0];
    if (!tag) return cite(parent, part);
    const node = document.createElement(tag);
    node.textContent = part.slice(trim, -trim);
    parent.append(node);
  });
}

export function markdown(source) {
  const root = document.createElement("div");
  root.className = "md";
  let block = null;
  let code = null;
  for (const line of String(source).split("\n")) {
    if (line.startsWith("```")) {
      if (code) code = null;
      else {
        code = document.createElement("pre");
        root.append(code);
      }
      block = null;
      continue;
    }
    if (code) {
      code.append(line + "\n");
      continue;
    }
    const heading = line.match(/^#{1,4}\s+(.*)/);
    const item = line.match(/^\s*(?:([-*])|\d+\.)\s+(.*)/);
    if (!line.trim()) {
      block = null;
    } else if (heading) {
      block = null;
      const node = document.createElement("h3");
      inline(node, heading[1]);
      root.append(node);
    } else if (item) {
      const tag = item[1] ? "UL" : "OL";
      if (block?.tagName !== tag) {
        block = document.createElement(tag);
        root.append(block);
      }
      const li = document.createElement("li");
      inline(li, item[2]);
      block.append(li);
    } else {
      if (block?.tagName !== "P") {
        block = document.createElement("p");
        root.append(block);
      } else {
        block.append(document.createElement("br"));
      }
      inline(block, line);
    }
  }
  return root;
}
