import { afterSave, api, byId, element, listRow, onForm } from "./api.js";

export function showBeneficiaries(state) {
  const list = byId("beneficiary-list");
  for (const item of state.beneficiaries) {
    list.append(listRow(item.name, item.bank, item.account));
  }
  if (!list.children.length) list.append(element("li", "No beneficiaries saved yet."));
  onForm("beneficiary-form", async (data) => {
    await api("/beneficiaries", "POST", data);
    afterSave("Beneficiary saved.");
  });
}
