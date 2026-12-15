// Shared, inline artwork for the customer workspace.
const paths = {
  avatar: '<rect width="24" height="24" rx="12" fill="#589bff" stroke="none"/><path fill="#ffca55" stroke="none" d="M0 17q5-5 12-2 8-1 12 3v6H0z"/><path fill="#ffa18c" stroke="none" d="M9 14l1-2c-2-1-2-3-.7-5.5 1-2.1 4.7-2.3 6.3.2 1.3 2.5-.3 4.5-1.9 5.6l.9 2.3c-.3 2.4-5.4 2.5-6 .2z"/><path fill="#913e39" stroke="none" d="M10 5.5c-1.8-.3-1.6-1.7.1-2 1.8-.7 2.6.8 4.2 1.4 2.7.5 3.2 3.7 1.4 5.4l-1.3-1c.8-.2.7-1.2.1-1.4l-1 .3c.3-1.2-.9-1.6-2.1-1.8z"/>',
  brand: '<path fill="currentColor" stroke="none" d="M7.5 1h10l3 3L4 20.5l-3-3v-10Zm14 4L24 7.5v10l-6.5 6.5h-10L5 21.5Zm.8-4.5 1.4 1.4-1.4 1.4-1.4-1.4ZM.5 22.4l1.4-1.4 1.4 1.4-1.4 1.4Z"/>',
  home: '<path fill="currentColor" stroke="none" d="m3.5 9 6.6-5.8a2.9 2.9 0 0 1 3.8 0L20.5 9a3 3 0 0 1 1 2.25v6.65a3.6 3.6 0 0 1-3.6 3.6H6.1a3.6 3.6 0 0 1-3.6-3.6v-6.65a3 3 0 0 1 1-2.25Z"/><path d="M12 15v2.3" stroke="var(--paper)"/>',
  history: '<path d="M5.8 4.6a9.6 9.6 0 0 1 12.4 0M21.1 8.9a9.7 9.7 0 0 1-3.6 11.4M6.5 20.3A9.7 9.7 0 0 1 2.9 8.9"/><circle cx="12" cy="12" r="6.5" fill="currentColor" stroke="none"/>',
  wallet: '<rect x="2" y="4" width="20" height="16" rx="4" fill="currentColor" stroke="none"/><path d="M2 10h20M6 16h3" stroke="var(--paper)"/>',
  rules: '<rect x="2" y="2" width="20" height="20" rx="5" fill="currentColor" stroke="none"/><path d="M12 17v-4.5m0 0A4.5 4.5 0 0 0 7.5 8H6m6 4.5A4.5 4.5 0 0 1 16.5 8H18M6 8l2-2M6 8l2 2m10-2-2-2m2 2-2 2" stroke="var(--paper)"/>',
  bell: '<path d="M4 17c1.5-1.8 2-3.5 2-7a6 6 0 1 1 12 0c0 3.5.5 5.2 2 7ZM9.5 20a3 3 0 0 0 5 0"/>',
  bank: '<path d="m2 8 10-5 10 5v2H2zM3 20h18M5 17v-5m5 5v-5m4 5v-5m5 5v-5"/><circle cx="12" cy="7" r=".5"/>',
  user: '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
  people: '<circle cx="9" cy="8" r="3"/><path d="M2 20a7 7 0 0 1 14 0m0-15a3 3 0 0 1 0 6m2 3a5 5 0 0 1 4 5"/>',
  shield: '<path d="m12 2 8 3v6c0 5-4 8-8 11-4-3-8-6-8-11V5z"/><path d="m8 11 3 3 5-5"/>',
  lock: '<rect x="4" y="10" width="16" height="11" rx="3"/><path d="M7 10V7a5 5 0 1 1 10 0v3m-5 4v3"/>',
  phone: '<rect x="5" y="2" width="14" height="20" rx="3"/><path d="M10 5h4m-3 13h2"/>',
  fingerprint: '<path d="M3 13a9 9 0 1 1 18 0m-14 3v-4a5 5 0 0 1 10 0c0 4-1 7-3 9m-3-9a1 1 0 0 1 2 0c0 4-.6 6-2 8m-6-1 1-2"/>',
  logout: '<path d="M9 4H6a3 3 0 0 0-3 3v10a3 3 0 0 0 3 3h3m6-13 5 5-5 5m-8-5h13"/>',
  trash: '<path d="M3 6h18m-15 0 1 15h10l1-15M9 6V3h6v3m-5 4v7m4-7v7"/>',
  download: '<path d="M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5"/>',
  copy: '<rect x="8" y="8" width="12" height="13" rx="3"/><path d="M15 5V4a1 1 0 0 0-1-1H5a2 2 0 0 0-2 2v10a2 2 0 0 0 2 2"/>',
  eye: '<path d="M1.5 12s4-7.5 10.5-7.5S22.5 12 22.5 12s-4 7.5-10.5 7.5S1.5 12 1.5 12Z"/><circle cx="12" cy="12" r="3.3"/>',
  eyeOff: '<path d="m2 2 20 20M10.6 10.6a2 2 0 0 0 2.8 2.8M9.9 4.2A10.2 10.2 0 0 1 12 4c6.5 0 10.5 8 10.5 8a18.5 18.5 0 0 1-2.6 3.8M6.1 6.1C3.2 8 1.5 12 1.5 12s4 8 10.5 8c1.5 0 2.8-.3 4-.9"/>',
  search: '<circle cx="10" cy="10" r="7"/><path d="m16 16 5 5"/>',
  filter: '<path d="M3 6h18M6 12h12m-9 6h6"/>',
  send: '<path d="m3 10 17-7-6 18-3-7-8-4Zm8 4 5-6"/>',
  arrow: '<path d="M19 12H5m6-6-6 6 6 6"/>',
  next: '<path d="m9 5 7 7-7 7"/>',
  close: '<path d="m6 6 12 12M18 6 6 18"/>',
  check: '<path d="m4 12 5 5L20 6" stroke-width="4"/>',
  mail: '<rect x="2" y="4" width="20" height="16" rx="3"/><path d="m3 6 9 7 9-7"/>',
  settings: '<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="3"/>',
};

export function icon(name) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  for (const [key, value] of Object.entries({ viewBox: "0 0 24 24", width: 20, height: 20, fill: "none",
    stroke: "currentColor", "stroke-width": 1.65, "stroke-linecap": "round", "stroke-linejoin": "round",
    "aria-hidden": "true", focusable: "false" })) node.setAttribute(key, value);
  node.innerHTML = paths[name];
  return node;
}

document.querySelectorAll("[data-icon]").forEach((item) => item.prepend(icon(item.dataset.icon)));

export function selectSegment(group, value) {
  for (const button of group.querySelectorAll("button[value]")) {
    button.setAttribute("aria-pressed", String(button.value === value));
  }
}

export function emptyState(message) {
  const box = document.createElement("div");
  box.className = "empty-state";
  const art = document.createElement("span");
  art.className = "empty-art";
  art.setAttribute("aria-hidden", "true");
  art.append(document.createElement("i"), document.createElement("i"), document.createElement("i"));
  const text = document.createElement("strong");
  text.textContent = message;
  box.append(art, text);
  return box;
}

document.querySelectorAll("[data-reveal]").forEach((button) => {
  const input = button.previousElementSibling;
  const label = (button.getAttribute("aria-label") || "password").replace(/^Show\s+/i, "");

  const update = () => {
    const visible = input.type === "text";
    button.replaceChildren(icon(visible ? "eyeOff" : "eye"));
    button.dataset.icon = visible ? "eyeOff" : "eye";
    button.setAttribute("aria-pressed", String(visible));
    button.setAttribute("aria-label", `${visible ? "Hide" : "Show"} ${label}`);
  };

  button.setAttribute("aria-pressed", "false");
  button.onclick = () => {
    input.type = input.type === "password" ? "text" : "password";
    update();
  };
});

export function setupSteps(container, steps) {
  container.replaceChildren(...steps.map(({ title, description, done, current }, index) => {
    const card = document.createElement("div");
    card.className = "step-card";
    card.toggleAttribute("data-current", Boolean(current));
    card.toggleAttribute("data-done", Boolean(done));
    const step = document.createElement("span");
    step.className = "step-label";
    step.textContent = "Step " + (index + 1);
    const status = document.createElement("span");
    status.className = "done-label";
    status.textContent = "✓ Done";
    const name = document.createElement("b");
    name.textContent = title;
    const text = document.createElement("p");
    text.textContent = description;
    card.append(step, status, name, text);
    return card;
  }));
}
