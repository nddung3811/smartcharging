const ALLOWED_TAGS = new Set([
  "A", "B", "BLOCKQUOTE", "BR", "CODE", "DEL", "EM", "H1", "H2", "H3",
  "H4", "H5", "H6", "HR", "I", "LI", "OL", "P", "PRE", "STRONG", "UL",
]);

function escapeHtml(value) {
  return value.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");
}

function inlineMarkdown(value) {
  return value
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
    .replace(/__([^_]+)__/g, "<strong>$1</strong>")
    .replace(/(?<!\*)\*([^*]+)\*(?!\*)/g, "<em>$1</em>")
    .replace(/~~([^~]+)~~/g, "<del>$1</del>")
    .replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, '<a href="$2">$1</a>');
}

function markdownToHtml(content) {
  const blocks = [];
  let source = String(content || "").replace(/```(?:\w+)?\n([\s\S]*?)```/g, (_, code) => {
    const key = `@@CODE${blocks.length}@@`;
    blocks.push(`<pre><code>${escapeHtml(code)}</code></pre>`);
    return key;
  });
  const lines = source.split(/\r?\n/);
  const output = [];
  for (let index = 0; index < lines.length;) {
    const line = lines[index];
    const codeBlock = line.match(/^@@CODE(\d+)@@$/);
    if (codeBlock) { output.push(blocks[Number(codeBlock[1])]); index += 1; continue; }

    const orderedItem = line.match(/^\s*\d+\.\s+(.+)$/);
    if (orderedItem) {
      output.push("<ol>");
      while (index < lines.length) {
        const item = lines[index].match(/^\s*\d+\.\s+(.+)$/);
        if (!item) break;
        output.push(`<li>${inlineMarkdown(item[1])}`);
        index += 1;
        while (index < lines.length && !lines[index].trim()) index += 1;
        const details = [];
        while (index < lines.length) {
          const detail = lines[index].match(/^\s*[-*]\s+(.+)$/);
          if (!detail) break;
          details.push(`<li>${inlineMarkdown(detail[1])}</li>`);
          index += 1;
          while (index < lines.length && !lines[index].trim()) index += 1;
        }
        if (details.length) output.push(`<ul>${details.join("")}</ul>`);
        output.push("</li>");
      }
      output.push("</ol>");
      continue;
    }

    const unorderedItem = line.match(/^\s*[-*]\s+(.+)$/);
    if (unorderedItem) {
      output.push("<ul>");
      while (index < lines.length) {
        const item = lines[index].match(/^\s*[-*]\s+(.+)$/);
        if (!item) break;
        output.push(`<li>${inlineMarkdown(item[1])}</li>`);
        index += 1;
        while (index < lines.length && !lines[index].trim()) index += 1;
      }
      output.push("</ul>");
      continue;
    }

    if (!line.trim()) { index += 1; continue; }
    const heading = line.match(/^(#{1,6})\s+(.+)$/);
    if (heading) output.push(`<h${heading[1].length}>${inlineMarkdown(heading[2])}</h${heading[1].length}>`);
    else if (line.startsWith("> ")) output.push(`<blockquote>${inlineMarkdown(line.slice(2))}</blockquote>`);
    else output.push(`<p>${inlineMarkdown(line)}</p>`);
    index += 1;
  }
  return output.join("");
}

export function safeMessageHtml(content) {
  const html = markdownToHtml(content);
  if (typeof DOMParser === "undefined") return escapeHtml(String(content || ""));
  const document = new DOMParser().parseFromString(html, "text/html");
  for (const element of [...document.body.querySelectorAll("*")]) {
    if (!ALLOWED_TAGS.has(element.tagName)) {
      element.replaceWith(...element.childNodes);
      continue;
    }
    for (const attribute of [...element.attributes]) {
      const allowedLinkAttribute = element.tagName === "A" && attribute.name === "href";
      if (!allowedLinkAttribute) element.removeAttribute(attribute.name);
    }
    if (element.tagName === "A") {
      const href = element.getAttribute("href") || "";
      if (!/^https?:\/\//i.test(href)) element.removeAttribute("href");
      else {
        element.setAttribute("target", "_blank");
        element.setAttribute("rel", "noopener noreferrer");
      }
    }
  }
  return document.body.innerHTML;
}
