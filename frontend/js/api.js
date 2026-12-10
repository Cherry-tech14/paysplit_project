export const sessionKey = "paysplit_token";
export const byId = (id) => document.getElementById(id);

const formatter = new Intl.NumberFormat("en-NG", { style: "currency", currency: "NGN" });
export const money = (value) => formatter.format(value);

export function element(tag, text) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  return node;
}

export function feedback(message, error = false) {
  const notice = byId("feedback");
  notice.textContent = message;
  notice.classList.toggle("error", error);
}

export function loginRedirect() {
  const next = encodeURIComponent(location.pathname + location.search + location.hash);
  location.replace("/?next=" + next);
}

export async function api(path, method = "GET", data) {
  const headers = {};
  const token = localStorage.getItem(sessionKey);
  if (token) headers.Authorization = "Bearer " + token;
  if (data !== undefined) headers["Content-Type"] = "application/json";
  const response = await fetch("/api" + path, { method, headers, body: JSON.stringify(data) });
  if (response.status === 401 && document.body.hasAttribute("data-private")) {
    localStorage.removeItem(sessionKey);
    loginRedirect();
  }
  const result = await response.json();
  if (!response.ok) {
    const error = new Error(result.error || "Request failed. Try again.");
    error.code = result.code;
    throw error;
  }
  return result;
}

export function onForm(id, submit) {
  const form = byId(id);
  const button = form.querySelector("button[type=submit], button:not([type])");
  button.disabled = false;
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (button.disabled) return;
    button.disabled = true;
    feedback("");
    try {
      await submit(Object.fromEntries(new FormData(form)));
    } catch (error) {
      feedback(error.message, true);
    } finally {
      button.disabled = false;
    }
  });
}

export function afterSave(message) {
  sessionStorage.setItem("paysplit_flash", message);
  location.reload();
}

export function workspace(state) {
  const links = [
    ["dashboard", "Dashboard"], ["beneficiaries", "Beneficiaries"], ["split-rules", "Split rules"],
    ["transactions", "Transactions"], ["savings", "Savings"], ["settings", "Settings"], ["kyc", "Verification"]
  ];
  const sidebar = byId("sidebar");
  const brand = sidebar.querySelector(".brand");
  const mark = element("span", "↗");
  mark.className = "brand-mark";
  mark.setAttribute("aria-hidden", "true");
  brand.prepend(mark);
  const nav = element("nav");
  nav.setAttribute("aria-label", "Workspace");
  for (const [slug, title] of links) {
    const link = element("a", title);
    link.href = "/pages/" + slug + ".html";
    if (slug === document.body.dataset.page) link.setAttribute("aria-current", "page");
    nav.append(link);
  }
  sidebar.append(nav);
  byId("wallet-mode").textContent = state.features.payments === "demo" ? "Simulated pay-ins" : "Paystack test checkout";
  const demoCheck = state.features.kyc === "demo";
  byId("verification-link").textContent = state.kyc
    ? (demoCheck ? "Demo check complete" : "Identity verified")
    : (demoCheck ? "Complete demo check" : "Verify identity");
  const flash = sessionStorage.getItem("paysplit_flash");
  if (flash) {
    feedback(flash);
    sessionStorage.removeItem("paysplit_flash");
  }
}

export function listRow(title, details, value) {
  const row = element("li");
  const label = element("span", title);
  if (details) label.append(element("small", details));
  row.append(label);
  if (value) row.append(element("strong", value));
  return row;
}
