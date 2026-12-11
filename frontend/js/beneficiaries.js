import { afterSave, api, byId, element, feedback, listRow, onForm } from "./api.js";

export async function showBeneficiaries(state) {
  const form = byId("beneficiary-form");
  const select = form.elements.bankCode;
  const linkOption = form.elements.linkPayout;
  let banks = [];
  if (state.features.payments === "paystack-test") {
    try {
      banks = await api("/banks");
    } catch (error) {
      feedback(error.message, true);
    }
  }
  for (const bank of banks) {
    const option = element("option", bank.name);
    option.value = bank.code;
    select.append(option);
  }

  let linking = null;
  function showBankFields() {
    const usePaystack = Boolean(linking) || linkOption.checked;
    byId("bank-name-field").hidden = usePaystack;
    form.elements.bank.disabled = usePaystack;
    byId("bank-code-field").hidden = !usePaystack;
    select.disabled = !usePaystack;
    byId("beneficiary-form-help").textContent = usePaystack
      ? "Paystack creates a test payout recipient. PaySplit keeps the last four digits."
      : "PaySplit keeps only the last four digits.";
  }
  function setLinking(item) {
    linking = item;
    form.reset();
    form.elements.name.readOnly = Boolean(item);
    byId("beneficiary-form-heading").textContent = item ? "Link a test payout recipient" : "Add a beneficiary";
    byId("save-beneficiary").textContent = item ? "Link payout" : "Save beneficiary";
    byId("cancel-payout-link").hidden = !item;
    linkOption.disabled = Boolean(item) || !banks.length;
    byId("new-payout-option").hidden = linkOption.disabled;
    showBankFields();
    if (item) {
      form.elements.name.value = item.name;
      select.value = banks.find((bank) => bank.name === item.bank)?.code || "";
      form.elements.account.focus();
    }
  }
  linkOption.onchange = showBankFields;
  setLinking(null);
  byId("cancel-payout-link").onclick = () => setLinking(null);

  const list = byId("beneficiary-list");
  for (const item of state.beneficiaries) {
    const row = listRow(item.name, item.payoutLinked ? item.bank + " · Test payout linked" : item.bank, item.account);
    if (banks.length && !item.payoutLinked) {
      const link = element("button", "Link payout");
      link.className = "secondary";
      link.setAttribute("aria-label", "Link a test payout for " + item.name);
      link.onclick = () => setLinking(item);
      row.append(link);
    }
    list.append(row);
  }
  if (!list.children.length) list.append(element("li", "No beneficiaries saved yet."));
  onForm("beneficiary-form", async (data) => {
    if (linking) {
      await api("/beneficiaries/link", "POST", { ...data, beneficiaryId: linking.id });
      afterSave("Beneficiary linked for Paystack test payouts.");
      return;
    }
    await api("/beneficiaries", "POST", data);
    afterSave("Beneficiary saved.");
  });
}
