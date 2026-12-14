import { icon } from "./ui.js";
const adminPage = document.body.dataset.page?.startsWith("admin");
export const sessionKey = adminPage ? "paysplit_admin_token" : "paysplit_token";
export const byId = (id) => document.getElementById(id);

const formatter = new Intl.NumberFormat("en-NG", { style: "currency", currency: "NGN" });
export const money = (value) => formatter.format(value);

export function element(tag, text) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  return node;
}

export function downloadFile(filename, mediaType, contents) {
  const url = URL.createObjectURL(new Blob(contents, { type: mediaType }));
  const link = element("a");
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function feedback(message, error = false) {
  const notice = document.querySelector("dialog[open] [data-dialog-feedback]") || byId("feedback");
  notice.textContent = message;
  notice.classList.toggle("error", error);
}

export function loginRedirect() {
  if (adminPage) {
    location.replace("/pages/admin-login.html");
    return;
  }
  const next = encodeURIComponent(location.pathname + location.search + location.hash);
  location.replace("/pages/login.html?next=" + next);
}

export async function api(path, method = "GET", data) {
  const headers = {};
  const token = localStorage.getItem(sessionKey);
  if (token) headers.Authorization = "Bearer " + token;
  if (data !== undefined) headers["Content-Type"] = "application/json";
  let response;
  try {
    response = await fetch("/api" + path, { method, headers, body: JSON.stringify(data) });
  } catch {
    throw new Error("Could not connect to PaySplit. Try again.");
  }
  if (response.status === 401 && document.body.hasAttribute("data-private")) {
    localStorage.removeItem(sessionKey);
    if (token) sessionStorage.setItem("paysplit_flash", "Your session ended. Sign in again to continue.");
    loginRedirect();
  }
  const contentType = response.headers.get("Content-Type") || "";
  if (response.ok && (contentType === "application/pdf" || contentType.startsWith("text/csv"))) return response.blob();
  const result = await response.json().catch(() => {
    throw new Error("PaySplit returned an unexpected response. Try again.");
  });
  if (!response.ok) {
    const error = new Error(result.error || "Request failed. Try again.");
    error.code = result.code;
    throw error;
  }
  return result;
}

export function onForm(id, submit) {
  const form = byId(id);
  const buttons = [...form.querySelectorAll("button[type=submit], button:not([type])")];
  buttons.forEach((button) => { button.disabled = false; });
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (buttons.some((button) => button.disabled)) return;
    const fields = Object.fromEntries(new FormData(form, event.submitter || undefined));
    buttons.forEach((button) => { button.disabled = true; });
    feedback("");
    try {
      await submit(fields);
    } catch (error) {
      feedback(error.message, true);
    } finally {
      buttons.forEach((button) => { button.disabled = false; });
    }
  });
}

export function afterSave(message, redirect) {
  sessionStorage.setItem("paysplit_flash", message);
  if (redirect) {
    location.replace(redirect);
  } else {
    location.reload();
  }
}

export function showFlash() {
  const flash = sessionStorage.getItem("paysplit_flash");
  if (flash) {
    feedback(flash);
    sessionStorage.removeItem("paysplit_flash");
  }
}

export function workspace(state) {
  const links = [
    ["dashboard", "Dashboard", "home"], ["transactions", "Transactions", "history"], ["wallets", "Destination", "wallet"],
    ["split-rules", "Split Rules", "rules"]
  ];
  const page = document.body.dataset.page;
  const currentPrimary = page === "beneficiaries" ? "wallets" : page;
  const sidebar = byId("sidebar");
  const brand = sidebar.querySelector(".brand");
  brand.prepend(icon("brand"));
  const nav = element("nav");
  nav.className = "primary-nav";
  nav.setAttribute("aria-label", "Workspace");
  for (const [slug, title, symbol] of links) {
    const link = element("a", title);
    link.href = "/pages/" + slug + ".html";
    if (slug === currentPrimary) link.setAttribute("aria-current", "page");
    link.prepend(icon(symbol));
    nav.append(link);
  }
  const actions = element("div");
  actions.className = "nav-actions";
  const search = element("a");
  search.className = "nav-action";
  search.href = "/pages/transactions.html";
  search.setAttribute("aria-label", "Search transactions");
  search.append(icon("search"));
  const bell = element("a");
  bell.className = "nav-action";
  bell.href = "/pages/notifications.html";
  bell.setAttribute("aria-label", state.unreadNotifications
    ? "Notifications, " + state.unreadNotifications + " unread" : "Notifications");
  bell.append(icon("bell"));
  if (state.unreadNotifications) {
    const count = element("span", String(state.unreadNotifications));
    count.className = "nav-count";
    bell.append(count);
  }
  if (page === "notifications") bell.setAttribute("aria-current", "page");
  const profile = element("a");
  profile.className = "nav-profile";
  profile.href = "/pages/settings.html";
  profile.setAttribute("aria-label", "Profile and settings");
  const avatar = element("span");
  avatar.className = "nav-avatar";
  avatar.append(icon("avatar"));
  const firstName = state.profile.firstName || state.user.name.trim().split(/\s+/)[0] || "Profile";
  profile.append(avatar, element("span", firstName));
  if (["settings", "kyc"].includes(page)) profile.setAttribute("aria-current", "page");
  actions.append(search, bell, profile);
  brand.after(nav, actions);
  window.PaySplitTheme?.mount(actions);
  const dock = document.querySelector(".home-dock");
  if (dock) {
    for (const [slug, title, symbol] of links.filter(([page]) =>
      ["dashboard", "transactions", "wallets", "split-rules"].includes(page))) {
      const link = element("a", title);
      link.href = "/pages/" + slug + ".html";
      link.prepend(icon(symbol));
      if (slug === currentPrimary) {
        link.setAttribute("aria-current", "page");
      }
      dock.append(link);
    }
  }
  const pageNames = {
    transactions: "Transactions", wallets: "Destinations", beneficiaries: "Destinations",
    "split-rules": "Split Rules", kyc: "Complete KYC", notifications: "Notifications", settings: "Profile"
  };
  const main = byId("main");
  if (main && pageNames[page] && !main.querySelector(".breadcrumb")) {
    const crumb = element("nav");
    crumb.className = "breadcrumb";
    crumb.setAttribute("aria-label", "Breadcrumb");
    const home = element("a", "Dashboard");
    home.href = "/pages/dashboard.html";
    const separator = element("span", "/");
    separator.setAttribute("aria-hidden", "true");
    crumb.append(home, separator, element("span", pageNames[page]));
    const anchor = main.querySelector(".page-head") || main.querySelector("h1");
    if (anchor) anchor.after(crumb);
    else {
      const notice = byId("feedback");
      if (notice) notice.after(crumb);
      else main.prepend(crumb);
    }
  }
  if (byId("wallet-mode")) byId("wallet-mode").textContent = {
    demo: "Demo funds", paystack: "Paystack Test Mode", hepaid: "HePaid Test Mode"
  }[state.salary.provider] || "";
  const demoCheck = state.features.kyc === "demo";
  if (byId("verification-link")) byId("verification-link").textContent = state.kyc
    ? (demoCheck ? "Demo check complete" : "Identity verified")
    : (demoCheck ? "Complete demo check" : "Verify identity");
  showFlash();
}

export function listRow(title, details, value) {
  const row = element("li");
  const label = element("span", title);
  if (details) label.append(element("small", details));
  row.append(label);
  if (value) row.append(element("strong", value));
  return row;
}

export function ruleLink(kind, id, hasRule) {
  const link = element("a", hasRule ? "Edit split rule" : "Create split rule");
  link.href = "/pages/split-rules.html?" + new URLSearchParams({ [kind]: id });
  return link;
}

export function operationReference(key, signature) {
  const saved = JSON.parse(sessionStorage.getItem(key) || "null");
  if (saved?.signature === signature) return saved.reference;
  const reference = Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) => byte.toString(16).padStart(2, "0")).join("");
  sessionStorage.setItem(key, JSON.stringify({ signature, reference }));
  return reference;
}

export function descriptionList(fields) {
  return fields.filter(([, value]) => value !== null && value !== undefined && value !== "")
    .flatMap(([label, value]) => [element("dt", label), element("dd", value)]);
}

export function confirmReview(title, content, action) {
  const dialog = element("dialog");
  const heading = element("h2", title);
  heading.id = "review-dialog-heading";
  dialog.setAttribute("aria-labelledby", heading.id);
  const form = element("form");
  form.method = "dialog";
  form.className = "dialog-actions";
  const cancel = element("button", "Cancel");
  cancel.className = "secondary";
  cancel.value = "cancel";
  cancel.autofocus = true;
  const confirm = element("button", action);
  confirm.value = "confirm";
  form.append(cancel, confirm);
  dialog.append(heading, content, form);
  document.body.append(dialog);
  return new Promise((resolve) => {
    dialog.addEventListener("close", () => {
      resolve(dialog.returnValue === "confirm");
      dialog.remove();
    }, { once: true });
    dialog.showModal();
  });
}

export async function copyText(text) {
  if (navigator.clipboard) return navigator.clipboard.writeText(text);
  const value = element("textarea");
  value.value = text;
  value.readOnly = true;
  document.body.append(value);
  value.select();
  const copied = document.execCommand("copy");
  value.remove();
  if (!copied) throw new Error("Select the details and copy them from the page.");
}
