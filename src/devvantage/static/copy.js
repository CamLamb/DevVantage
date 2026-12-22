// "Copy as": put the current page on the clipboard as Confluence HTML or Markdown.
const MARKS = {
  "🔴": ".red, .over, .sev.critical, .sev.high, .card.sev-critical, .card.sev-high",
  "🟡": ".amber, .soon, .sev.medium, .card.sev-medium",
};
const BLOCKS = /^(p|div|table|ul|aside|details|summary)$/;

// A copy of the page that reads well without our CSS: no buttons or local links,
// one line per card, and an emoji where the page uses red or amber.
function cleanPage() {
  const page = document.querySelector("main").cloneNode(true);
  page.querySelector(".copy-as").remove();
  page.querySelectorAll("[aria-hidden]").forEach((e) => e.remove());
  page.querySelectorAll("a").forEach((a) => {
    if (a.origin === location.origin) a.replaceWith(...a.childNodes);
  });
  page.querySelectorAll("small").forEach((s) => s.before(" "));
  page.querySelectorAll(".card").forEach((card) => {
    const text = [...card.children].map((c) => c.textContent.trim()).join(": ");
    const line = document.createElement("p");
    line.className = card.className;
    if (card.href) {
      const link = line.appendChild(document.createElement("a"));
      link.href = card.href;
      link.textContent = text;
    } else line.textContent = text;
    card.replaceWith(line);
  });
  page.querySelectorAll(".groups > div").forEach((group) => {
    const list = document.createElement("ul");
    group.querySelectorAll("a").forEach((a) => {
      const item = list.appendChild(document.createElement("li"));
      item.append(a);
    });
    group.append(list);
  });
  page.querySelectorAll("a").forEach((a) => a.after(" "));
  for (const [mark, selector] of Object.entries(MARKS)) {
    page.querySelectorAll(selector).forEach((e) => e.prepend(mark + " "));
  }
  const asOf = page.querySelector(".as-of");
  if (asOf) {
    const em = document.createElement("em");
    em.textContent = asOf.textContent;
    asOf.replaceChildren(em);
    page.prepend(asOf);
  }
  page
    .querySelectorAll("details, summary, aside")
    .forEach((e) => e.replaceWith(...e.childNodes));
  page.querySelectorAll("*").forEach((e) => {
    [...e.attributes]
      .filter((a) => !["href", "colspan"].includes(a.name))
      .forEach((a) => e.removeAttribute(a.name));
  });
  return page;
}

function markdown(node) {
  if (node.nodeType === 3) return node.textContent.replace(/\s+/g, " ");
  const text = [...node.childNodes].map(markdown).join("");
  const tag = node.localName;
  if (/^h\d$/.test(tag)) return `\n\n${"#".repeat(tag[1])} ${text.trim()}\n\n`;
  if (tag === "a") return `[${text}](${node.getAttribute("href")})`;
  if (tag === "b" || tag === "strong") return `**${text}**`;
  if (tag === "em") return `*${text}*`;
  if (tag === "code") return `\`${text}\``;
  if (tag === "li") return `- ${text.trim()}\n`;
  if (tag === "tr") {
    const cells = [...node.cells].flatMap((c) => [
      markdown(c).trim().replaceAll("|", "\\|"),
      ...Array(c.colSpan - 1).fill(""),
    ]);
    const row = `| ${cells.join(" | ")} |\n`;
    return node.parentNode.localName === "thead"
      ? `${row}|${"---|".repeat(cells.length)}\n`
      : row;
  }
  return BLOCKS.test(tag) ? `\n\n${text.trim()}\n\n` : text;
}

async function copyPage(format) {
  if (format === "png") {
    // Hand the clipboard a promise so a slow render doesn't outlast the click.
    const image = fetch(
      `/png?page=${encodeURIComponent(location.pathname)}`,
    ).then((r) => {
      if (!r.ok) throw new Error(r.status);
      return r.blob();
    });
    return navigator.clipboard.write([
      new ClipboardItem({ "image/png": image }),
    ]);
  }
  const page = cleanPage();
  const text =
    markdown(page)
      .replace(/[ \t]*\n[ \t]*/g, "\n")
      .replace(/\n{3,}/g, "\n\n")
      .trim() + "\n";
  const blob = (type, data) => new Blob([data], { type });
  const items = { "text/plain": blob("text/plain", text) };
  if (format === "confluence")
    items["text/html"] = blob("text/html", page.innerHTML);
  await navigator.clipboard.write([new ClipboardItem(items)]);
}

const box = document.querySelector(".copy-as");
const button = box.querySelector(".copy-button");
const menu = box.querySelector("[role=menu]");
const status = box.querySelector("[role=status]");

function setMenu(open) {
  menu.hidden = !open;
  button.setAttribute("aria-expanded", open);
  if (open) menu.querySelector("button").focus();
}

function say(label, state, ms) {
  button.firstChild.textContent = label;
  button.dataset.state = state;
  status.textContent = label;
  setTimeout(() => {
    button.firstChild.textContent = "Copy as ";
    delete button.dataset.state;
    status.textContent = "";
  }, ms);
}

button.addEventListener("click", () => setMenu(menu.hidden));
menu.addEventListener("click", async (e) => {
  const item = e.target.closest("[data-format]");
  if (!item) return;
  setMenu(false);
  button.focus();
  try {
    if (item.dataset.format === "png")
      button.firstChild.textContent = "Copying… ";
    await copyPage(item.dataset.format);
    say("Copied ✓", "done", 2000);
  } catch {
    say("Couldn't copy", "failed", 3000);
  }
});
document.addEventListener("click", (e) => {
  if (!box.contains(e.target)) setMenu(false);
});
box.addEventListener("keydown", (e) => {
  if (e.key !== "Escape" || menu.hidden) return;
  setMenu(false);
  button.focus();
});
