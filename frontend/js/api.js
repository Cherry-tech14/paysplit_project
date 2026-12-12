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
    ["dashboard", "Home", "home"], ["transactions", "History", "history"], ["wallets", "Wallets", "wallet"],
    ["beneficiaries", "Beneficiaries", "people"], ["split-rules", "Split Rules", "rules"],
    ["notifications", "Notifications", "bell"], ["settings", "Profile", "user"], ["kyc", "Verification", "shield"]
  ];
  const sidebar = byId("sidebar");
  const brand = sidebar.querySelector(".brand");
  brand.prepend(icon("brand"));
  const nav = element("nav");
  nav.setAttribute("aria-label", "Workspace");
  for (const [slug, title, symbol] of links) {
    const link = element("a", title);
    link.href = "/pages/" + slug + ".html";
    if (slug === "notifications" && state.unreadNotifications) {
      link.textContent += " (" + state.unreadNotifications + ")";
      link.setAttribute("aria-label", title + ", " + state.unreadNotifications + " unread");
    }
    if (slug === document.body.dataset.page) link.setAttribute("aria-current", "page");
    link.prepend(icon(symbol));
    nav.append(link);
  }
  brand.after(nav);
  const dock = document.querySelector(".home-dock");
  if (dock) {
    for (const [slug, title, symbol] of links.filter(([page]) =>
      ["dashboard", "transactions", "wallets", "split-rules"].includes(page))) {
      const link = element("a", slug === "wallets" ? "Destination" : title);
      link.href = "/pages/" + slug + ".html";
      link.prepend(icon(symbol));
      if (slug === document.body.dataset.page || (slug === "wallets" && document.body.dataset.page === "beneficiaries")) {
        link.setAttribute("aria-current", "page");
      }
      dock.append(link);
    }
  }
  if (byId("wallet-mode")) byId("wallet-mode").textContent = { demo: "Demo funds", paystack: "Paystack Test Mode" }[state.salary.provider] || "";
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
