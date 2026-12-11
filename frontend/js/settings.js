import { afterSave, api, byId, downloadFile, feedback, sessionKey } from "./api.js";

export function showSettings(state) {
  byId("profile-name").textContent = state.user.name;
  byId("profile-email").textContent = state.user.email;
  byId("profile-id").textContent = state.user.id;
  byId("auth-mode").textContent = state.features.auth;
  byId("kyc-summary").textContent = state.kyc ? "Verification completed." : "Verification is required to run a split.";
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
      await api("/account", "DELETE");
      localStorage.removeItem(sessionKey);
      sessionStorage.removeItem("paysplit_checkout_" + state.user.id);
      afterSave("Your PaySplit account was deleted.", "/");
    } catch (error) {
      notice.textContent = error.message;
      notice.hidden = false;
    } finally {
      confirm.disabled = cancel.disabled = false;
      confirm.textContent = "Delete account";
    }
  });
}
