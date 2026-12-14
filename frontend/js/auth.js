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
const switchingAccount = new URLSearchParams(location.search).get("switch-account") === "1";
const initialHash = new URLSearchParams(location.hash.slice(1));
let verificationToken = initialHash.get("verify-email");
const providerConfirmed = initialHash.has("access_token") || initialHash.has("refresh_token")
  || initialHash.get("type") === "signup";
const confirmationError = initialHash.get("error_description") || initialHash.get("error");
const confirmed = new URLSearchParams(location.search).get("confirmed") === "1";
const confirmationLanding = providerConfirmed || confirmed;
if (providerConfirmed || verificationToken) history.replaceState(null, "", location.pathname + location.search);
if (!registering && !switchingAccount && !verificationToken && !confirmationLanding && !confirmationError
  && localStorage.getItem(sessionKey)) {
  location.replace(destination());
} else {
  const form = byId("account-form");
  const entry = byId("auth-entry");
  const check = byId("email-check");
  const recovery = byId("recovery-panel");
  const resend = byId("resend-confirmation");
  const verify = byId("verify-email");
  const emailInput = form.elements.email;
  if (!registering) showFlash();

  function showEntry() {
    check.hidden = true;
    entry.hidden = Boolean(recovery && location.hash === "#recovery");
    if (recovery) recovery.hidden = !entry.hidden;
  }
  function showEmail(message) {
    entry.hidden = true;
    if (recovery) recovery.hidden = true;
    check.hidden = false;
    byId("email-instructions").textContent = message;
    verify.hidden = !verificationToken;
    resend.hidden = Boolean(verificationToken);
    check.querySelector("h1").focus();
  }
  window.addEventListener("hashchange", showEntry);
  showEntry();
  if (verificationToken) {
    showEmail("Confirm your email to activate your PaySplit account.");
  } else if (confirmationLanding || confirmationError) {
    showEmail(confirmationError || "Email confirmed. Sign in to finish setup.");
    verify.hidden = resend.hidden = true;
  }
  byId("back-to-account").onclick = () => {
    verificationToken = null;
    feedback("");
    showEntry();
    emailInput.focus();
  };
  verify.onclick = async () => {
    verify.disabled = true;
    try {
      await api("/confirm-email", "POST", { token: verificationToken });
      afterSave("Email verified. Sign in to continue.", "/pages/login.html?switch-account=1");
    } catch (error) {
      feedback(error.message, true);
      verify.disabled = false;
    }
  };
  resend.onclick = async () => {
    resend.disabled = true;
    try {
      await api("/resend-confirmation", "POST", { email: emailInput.value.trim() });
      feedback("If this account is awaiting confirmation, check your inbox and spam folder for the newest link.");
    } catch (error) {
      feedback(error.message, true);
    } finally {
      resend.disabled = false;
    }
  };
  onForm("account-form", async (fields) => {
    let result;
    try {
      result = await api(registering ? "/register" : "/login", "POST", fields);
    } catch (error) {
      if (error.code === "email_not_confirmed") showEmail("Confirm the link sent to " + fields.email + ".");
      throw error;
    }
    const email = fields.email.trim().toLowerCase();
    if (registering) sessionStorage.setItem("paysplit_welcome_email", email);
    if (result.confirmationRequired) {
      verificationToken = result.demoToken || null;
      verify.textContent = verificationToken ? "Confirm demo email" : "Verify Email";
      showEmail(verificationToken ? "Confirm your email for this local demo account."
        : "Open the confirmation link sent to " + fields.email + ", then sign in.");
      return;
    }
    localStorage.setItem(sessionKey, result.token);
    let next = destination();
    if (sessionStorage.getItem("paysplit_welcome_email") === email || confirmed) {
      sessionStorage.removeItem("paysplit_welcome_email");
      if (next === "/pages/dashboard.html") next += "#welcome";
    }
    location.replace(next);
  });
}
