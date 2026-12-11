import { afterSave, api, byId, feedback, onForm, sessionKey, showFlash } from "./api.js";

function destination() {
  const next = new URLSearchParams(location.search).get("next");
  if (next?.startsWith("/pages/")) {
    const url = new URL(next, location.origin);
    const pages = /^\/pages\/(dashboard|beneficiaries|split-rules|transactions|wallets|savings|notifications|settings|kyc)\.html$/;
    if (url.origin === location.origin && pages.test(url.pathname)) return url.pathname + url.search + url.hash;
  }
  return "/pages/dashboard.html";
}

const registering = document.body.dataset.page === "register";
let verificationToken = new URLSearchParams(location.hash.slice(1)).get("verify-email");
if (localStorage.getItem(sessionKey) && !verificationToken) {
  location.replace(destination());
} else {
  if (!registering) showFlash();
  const resend = byId("resend-confirmation");
  const verify = byId("verify-email");
  const emailInput = byId("account-form").elements.email;
  if (verificationToken) {
    verify.hidden = false;
    history.replaceState(null, "", location.pathname + location.search);
    feedback("Confirm your email to activate your PaySplit account.");
  }
  verify.onclick = async () => {
    verify.disabled = true;
    try {
      await api("/confirm-email", "POST", { token: verificationToken });
      afterSave("Email verified. Sign in to continue.", "/");
    } catch (error) {
      feedback(error.message, true);
      verify.disabled = false;
    }
  };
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
      if (result.demoToken) {
        verificationToken = result.demoToken;
        verify.textContent = "Confirm demo email";
        verify.hidden = false;
        feedback("Confirm your email for this local demo account.");
        return;
      }
      resend.hidden = false;
      feedback("Check the inbox and spam folder for " + fields.email + ". Open the confirmation link, then sign in. If you already confirmed, sign in now.");
      return;
    }
    localStorage.setItem(sessionKey, result.token);
    location.replace(destination());
  });
}
