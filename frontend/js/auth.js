import { api, feedback, onForm, sessionKey } from "./api.js";

function destination() {
  const next = new URLSearchParams(location.search).get("next");
  if (next?.startsWith("/pages/")) {
    const url = new URL(next, location.origin);
    const pages = /^\/pages\/(dashboard|beneficiaries|split-rules|transactions|savings|settings|kyc)\.html$/;
    if (url.origin === location.origin && pages.test(url.pathname)) return url.pathname + url.search + url.hash;
  }
  return "/pages/dashboard.html";
}

const registering = document.body.dataset.page === "register";
if (localStorage.getItem(sessionKey)) {
  location.replace(destination());
} else {
  onForm("account-form", async (fields) => {
    const result = await api(registering ? "/register" : "/login", "POST", fields);
    if (result.confirmationRequired) {
      feedback("Check your email to confirm your address, then sign in.");
      return;
    }
    localStorage.setItem(sessionKey, result.token);
    location.replace(destination());
  });
}
