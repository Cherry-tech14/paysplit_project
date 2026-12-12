import { afterSave, api, byId, copyText, descriptionList, downloadFile, element, feedback, money, onForm, sessionKey } from "./api.js";
import { setSalarySharing } from "./salary.js";

export function showSettings(state) {
  byId("profile-name").textContent = state.user.name;
  byId("profile-email").textContent = state.user.email;
  byId("profile-id").textContent = state.user.id;
  byId("copy-profile-id").onclick = async () => {
    try { await copyText(state.user.id); feedback("Account ID copied."); }
    catch (error) { feedback(error.message, true); }
  };
  const panels = [...document.querySelectorAll("[data-profile-panel]")];
  const titles = { profile: "Profile Details", account: "Account Details", preferences: "Notification",
    password: "Password", authentication: "2 Factor Authentication", devices: "Device Management", biometrics: "Biometrics" };
  function showPanel() {
    const hash = location.hash.slice(1);
    const panel = panels.find((item) => item.id === hash) || byId("profile-home");
    const home = panel.id === "profile-home";
    for (const item of panels) item.hidden = item !== panel;
    byId("profile-title").textContent = titles[panel.id] || "Profile";
    byId("profile-header").classList.toggle("center", home);
    const back = byId("profile-back");
    back.href = home ? "/pages/dashboard.html" : "#profile-home";
    back.setAttribute("aria-label", home ? "Back to Home" : "Back to Profile");
    window.scrollTo(0, 0);
  }
  showPanel();
  window.addEventListener("hashchange", () => { showPanel(); byId("profile-title").focus(); });
  byId("auth-mode").textContent = state.features.auth;
  byId("kyc-summary").textContent = state.kyc ? "Verification completed." : "Verification is required to run a split.";
  const fields = byId("profile-form").elements;
  for (const region of state.regions) {
    const option = element("option", region.name);
    option.value = region.code;
    fields.country.append(option);
  }
  byId("profile-email-field").value = state.user.email;
  const latestSalary = state.salary.payments[0];
  byId("profile-salary").value = latestSalary ? money(latestSalary.amount) : "Awaiting first salary";
  fields.firstName.value = state.profile.firstName;
  fields.lastName.value = state.profile.lastName;
  fields.country.value = state.profile.country || "NG";
  fields.phone.value = state.profile.phone || "";
  fields.salaryDay.value = state.profile.salaryDay || "";
  byId("profile-current-password").hidden = !state.profile.phone && !state.profile.firstName;
  onForm("profile-form", async (data) => {
    await api("/profile", "PATCH", data);
    afterSave("Profile saved.", state.kyc ? undefined : "/pages/kyc.html");
  });
  const preferences = byId("notification-form").elements.emailNotifications;
  preferences.checked = state.profile.emailNotifications;
  onForm("notification-form", async () => {
    await api("/profile", "PATCH", { emailNotifications: preferences.checked });
    feedback("Notification preferences saved.");
  });
  const salary = state.salary.account;
  if (salary?.status === "active") {
    byId("settings-salary").hidden = false;
    byId("settings-account-number").textContent = salary.accountNumber;
    byId("settings-salary-details").append(...descriptionList(
      [["Account name", salary.accountName], ["Bank name", salary.bank]]));
    setSalarySharing(salary, byId("settings-copy-salary"), byId("settings-share-salary"));
  } else {
    byId("settings-salary-empty").hidden = false;
    byId("account-setup-note").textContent = salary?.message || (state.kyc ? "Your salary account has not been provisioned yet." : "Complete verification to set up a salary account.");
  }
  const exportButton = byId("export-account");
  exportButton.disabled = false;
  exportButton.onclick = async () => {
    exportButton.disabled = true;
    try {
      const data = await api("/account/export");
      downloadFile("paysplit-account.json", "application/json", [JSON.stringify(data, null, 2)]);
      feedback("Your account data is ready to download.");
    } catch (error) {
      feedback(error.message, true);
    } finally {
      exportButton.disabled = false;
    }
  };
  byId("sign-out-device").onclick = byId("sign-out").onclick = async () => {
    try {
      await api("/logout", "POST");
      localStorage.removeItem(sessionKey);
      location.replace("/pages/login.html");
    } catch (error) {
      feedback(error.message, true);
    }
  };

  const trigger = byId("delete-account");
  const dialog = byId("delete-account-dialog");
  const cancel = byId("cancel-delete-account");
  const confirm = byId("confirm-delete-account");
  const notice = byId("delete-account-error");
  trigger.disabled = false;
  trigger.onclick = () => {
    notice.hidden = true;
    dialog.showModal();
  };
  cancel.onclick = () => dialog.close();
  dialog.addEventListener("cancel", (event) => {
    if (confirm.disabled) event.preventDefault();
  });
  dialog.addEventListener("close", () => trigger.focus());
  byId("delete-account-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    if (confirm.disabled) return;
    confirm.disabled = cancel.disabled = true;
    confirm.textContent = "Deleting…";
    notice.hidden = true;
    try {
      const currentPassword = byId("delete-account-form").elements.currentPassword.value;
      await api("/account", "DELETE", { currentPassword });
      localStorage.removeItem(sessionKey);
      sessionStorage.removeItem("paysplit_checkout_" + state.user.id);
      afterSave("Your PaySplit account was closed.", "/pages/login.html");
    } catch (error) {
      notice.textContent = error.message;
      notice.hidden = false;
    } finally {
      confirm.disabled = cancel.disabled = false;
      confirm.textContent = "Close account";
    }
  });
}
