import { api, byId, feedback, onForm, sessionKey, showFlash } from "./api.js";

function destination() {
  const next = new URLSearchParams(location.search).get("next");
  if (next?.startsWith("/pages/")) {
    const url = new URL(next, location.origin);
    const pages = /^\/pages\/(dashboard|beneficiaries|split-rules|transactions|savings|notifications|settings|kyc)\.html$/;
    if (url.origin === location.origin && pages.test(url.pathname)) return url.pathname + url.search + url.hash;
  }
  return "/pages/dashboard.html";
}

const registering = document.body.dataset.page === "register";
if (localStorage.getItem(sessionKey)) {
  location.replace(destination());
} else {
  if (!registering) showFlash();
  const resend = byId("resend-confirmation");
  const emailInput = byId("account-form").elements.email;
  resend.addEventListener("click", async () => {
    if (!emailInput.reportValidity()) return;
    const email = emailInput.value.trim();
    resend.disabled = true;
    feedback("Requesting a confirmation link…");
    try {
      await api("/resend-confirmation", "POST", { email });
      feedback("If " + email + " is awaiting confirmation, check its inbox and spam folder for the newest link.");
    } catch (error) {
      feedback(error.message, true);
    } finally {
      resend.disabled = false;
    }
  });

  onForm("account-form", async (fields) => {
    resend.hidden = true;
    let result;
    try {
      result = await api(registering ? "/register" : "/login", "POST", fields);
    } catch (error) {
      resend.hidden = error.code !== "email_not_confirmed";
      throw error;
    }
    if (result.confirmationRequired) {
      resend.hidden = false;
      feedback("Check the inbox and spam folder for " + fields.email + ". Open the confirmation link, then sign in. If you already confirmed, sign in now.");
      return;
    }
    localStorage.setItem(sessionKey, result.token);
    location.replace(destination());
  });
}
