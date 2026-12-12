(() => {
  const preferenceKey = "paysplit_theme";
  const root = document.documentElement;
  const toggle = document.createElement("button");
  toggle.type = "button";
  toggle.className = "secondary theme-toggle";

  function savedTheme() {
    try {
      return localStorage.getItem(preferenceKey) === "dark" ? "dark" : "light";
    } catch {
      return root.dataset.theme || "light";
    }
  }

  function applyTheme(theme) {
    root.dataset.theme = theme;
    const nextMode = theme === "dark" ? "Light mode" : "Dark mode";
    toggle.textContent = nextMode;
    toggle.setAttribute("aria-label", "Switch to " + nextMode.toLowerCase());
  }

  applyTheme(savedTheme());

  toggle.addEventListener("click", () => {
    const theme = root.dataset.theme === "dark" ? "light" : "dark";
    applyTheme(theme);
    try {
      localStorage.setItem(preferenceKey, theme);
    } catch {
      // The selection still applies on the current page when storage is unavailable.
    }
  });

  document.addEventListener("DOMContentLoaded", () => {
    const verificationLink = document.querySelector(".topbar #verification-link");
    const slot = document.querySelector("[data-theme-slot]");
    if (slot) {
      slot.append(toggle);
    } else if (verificationLink) {
      const actions = document.createElement("div");
      actions.className = "topbar-actions";
      verificationLink.after(actions);
      actions.append(verificationLink, toggle);
    } else {
      const sidebar = document.querySelector(".sidebar");
      if (sidebar) sidebar.append(toggle);
      else document.querySelector(".auth-form")?.prepend(toggle);
    }
  });

  window.addEventListener("pageshow", (event) => {
    if (event.persisted) applyTheme(savedTheme());
  });
})();
