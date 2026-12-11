import { afterSave, api, byId, descriptionList, downloadFile, element, feedback, onForm, sessionKey } from "./api.js";
import { setSalarySharing } from "./salary.js";

export function showSettings(state) {
  byId("profile-name").textContent = state.user.name;
  byId("profile-email").textContent = state.user.email;
  byId("profile-id").textContent = state.user.id;
  byId("auth-mode").textContent = state.features.auth;
  byId("kyc-summary").textContent = state.kyc ? "Verification completed." : "Verification is required to run a split.";
  const fields = byId("profile-form").elements;
  for (const region of state.regions) {
    const option = element("option", region.name);
    option.value = region.code;
    fields.country.append(option);
  }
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
    byId("settings-salary-details").append(...descriptionList(
      [["Account name", salary.accountName], ["Bank", salary.bank], ["Account number", salary.accountNumber]]));
    setSalarySharing(salary, byId("settings-copy-salary"), byId("settings-share-salary"));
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
  byId("sign-out").onclick = async () => {
    try {
      await api("/logout", "POST");
      localStorage.removeItem(sessionKey);
      location.replace("/");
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
      afterSave("Your PaySplit account was closed.", "/");
    } catch (error) {
      notice.textContent = error.message;
      notice.hidden = false;
    } finally {
      confirm.disabled = cancel.disabled = false;
      confirm.textContent = "Close account";
    }
  });
}
