// Small behaviours the HTML fragments rely on. No inline handlers.
document.addEventListener("change", (ev) => {
  const el = ev.target;
  if (el.id === "project-picker" && window.htmx) {
    htmx.ajax("GET", "/f" + el.value, { target: "#main" });
    history.pushState({}, "", el.value);
  }
});

document.addEventListener("click", async (ev) => {
  const btn = ev.target.closest(".copy-btn");
  if (!btn) return;
  const code = btn.parentElement.querySelector("code");
  try {
    await navigator.clipboard.writeText(code.textContent);
    btn.textContent = "Copied";
  } catch {
    btn.textContent = "Select and copy";
  }
  setTimeout(() => (btn.textContent = "Copy"), 1500);
});

// Back and forward reload the right view.
window.addEventListener("popstate", () => {
  if (window.htmx) htmx.ajax("GET", "/f" + (location.pathname === "/" ? "/home" : location.pathname), { target: "#main" });
});
