(() => {
  const preferenceKey = "paysplit_theme";
  const root = document.documentElement;
  const toggle = document.createElement("button");
  const metaColor = document.querySelector('meta[name="theme-color"]');
  toggle.type = "button";
  toggle.className = "theme-toggle";
  toggle.innerHTML = `
    <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.7"
      stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">
      <path class="theme-icon-moon" d="M20.5 14.3A8.5 8.5 0 0 1 9.7 3.5 8.5 8.5 0 1 0 20.5 14.3Z"/>
      <g class="theme-icon-sun">
        <circle cx="12" cy="12" r="3.5"/><path d="M12 2v2.2M12 19.8V22M4.9 4.9l1.6 1.6m11 11 1.6 1.6M2 12h2.2M19.8 12H22M4.9 19.1l1.6-1.6m11-11 1.6-1.6"/>
      </g>
    </svg>
    <span data-theme-label>Dark mode</span>`;

  function savedTheme() {
    try {
      return localStorage.getItem(preferenceKey) === "dark" ? "dark" : "light";
    } catch {
      return root.dataset.theme || "light";
    }
  }

  function applyTheme(theme) {
    root.dataset.theme = theme;
    toggle.dataset.themeState = theme;
    toggle.setAttribute("aria-pressed", String(theme === "dark"));
    const nextMode = theme === "dark" ? "Light mode" : "Dark mode";
    toggle.setAttribute("aria-label", "Switch to " + nextMode.toLowerCase());
    toggle.title = "Switch to " + nextMode.toLowerCase();
    toggle.querySelector("[data-theme-label]").textContent = nextMode;
    if (metaColor) metaColor.content = theme === "dark" ? "#11181d" : "#f7f7f7";
  }

  function mount(target) {
    const container = target
      || document.querySelector("[data-theme-slot]")
      || document.querySelector(".nav-actions")
      || document.querySelector(".topbar")
      || document.querySelector(".auth-form")
      || document.querySelector(".sidebar");
    if (!container) return false;
    if (toggle.parentElement !== container) container.append(toggle);
    return true;
  }

  applyTheme(savedTheme());
  toggle.addEventListener("click", () => {
    const theme = root.dataset.theme === "dark" ? "light" : "dark";
    applyTheme(theme);
    try {
      localStorage.setItem(preferenceKey, theme);
    } catch {
    }
  });

  document.addEventListener("DOMContentLoaded", () => {
    mount();
    new MutationObserver(() => {
      if (!toggle.isConnected) mount();
    }).observe(document.body, { childList: true, subtree: true });
  });

  window.addEventListener("pageshow", (event) => {
    if (event.persisted) applyTheme(savedTheme());
  });
  window.addEventListener("storage", (event) => {
    if (event.key === preferenceKey) applyTheme(savedTheme());
  });

  window.PaySplitTheme = { mount, applyTheme };
})();
