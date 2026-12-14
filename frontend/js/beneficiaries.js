import { afterSave, api, byId, confirmReview, descriptionList, element, feedback, onForm, ruleLink } from "./api.js";
import { showActivity } from "./transactions.js";
import { icon } from "./ui.js";

export async function showBeneficiaries(state) {
  const id = new URLSearchParams(location.search).get("id");
  const selected = id ? await api("/beneficiaries/" + encodeURIComponent(id)) : null;
  const form = byId("beneficiary-form");
  const fields = form.elements;
  const bankProvider = ["paystack-test", "hepaid-test"].includes(state.features.payments);
  const providerName = state.features.payments === "hepaid-test" ? "HePaid" : "Paystack";
  let banks = [];
  let bankIssue = "";
  if (bankProvider) {
    try {
      banks = await api("/banks");
    } catch (error) {
      bankIssue = error.message;
    }
  }
  byId("bank-name-field").hidden = bankProvider;
  fields.bank.disabled = bankProvider;
  byId("bank-code-field").hidden = !bankProvider;
  fields.bankCode.disabled = !bankProvider;
  for (const bank of banks) {
    const option = element("option", bank.name);
    option.value = bank.code;
    fields.bankCode.append(option);
  }
  byId("beneficiary-form-help").textContent = bankIssue || (bankProvider
    ? "PaySplit checks the account with " + providerName + " so you can confirm the account name. The saved number is masked."
    : "Use a fictional bank account for this demo. PaySplit saves the last four digits.");
  fields.category.value = "Other";

  const list = byId("beneficiary-list");
  for (const [index, item] of state.beneficiaries.entries()) {
    const row = element("li");
    row.className = "beneficiary-row";
    row.dataset.tone = index % 3 === 0 ? "green" : index % 3 === 1 ? "red" : "blue";
    const recipient = element("span");
    recipient.className = "beneficiary-recipient";
    const avatar = element("span");
    avatar.className = "beneficiary-avatar";
    avatar.append(icon("people"));
    const copy = element("span");
    copy.append(element("strong", item.name), element("small", "External transfer"));
    recipient.append(avatar, copy);
    const bank = element("span", item.bank);
    const account = element("span", item.account);
    const category = element("span", item.category);
    category.className = "beneficiary-category";
    const detail = element("a", "View");
    detail.setAttribute("aria-label", "View " + item.name);
    detail.href = "/pages/beneficiaries.html?id=" + encodeURIComponent(item.id);
    detail.className = "beneficiary-action";
    row.append(recipient, bank, account, category, detail);
    list.append(row);
  }
  if (!list.children.length) list.append(element("li", "No beneficiaries saved yet."));

  const card = byId("beneficiary-form-card");
  const path = selected ? "/beneficiaries/" + encodeURIComponent(selected.id) : "/beneficiaries";
  card.hidden = true;
  byId("new-beneficiary").onclick = () => {
    form.reset();
    fields.category.value = "Other";
    byId("beneficiary-form-heading").textContent = "Add Recipient/Beneficiary";
    byId("save-beneficiary").textContent = "Save beneficiary";
    byId("beneficiary-save-rule").hidden = false;
    byId("cancel-payout-link").hidden = false;
    byId("cancel-payout-link").onclick = () => { card.hidden = true; };
    card.hidden = false;
    fields.name.focus();
  };
  if (selected) {
    showDetail(selected, path);
    byId("edit-payout").onclick = () => {
      card.hidden = false;
      fields.name.value = selected.name;
      fields.category.value = selected.category;
      fields.narration.value = selected.narration;
      fields.bank.value = selected.bank;
      fields.bankCode.value = selected.bankCode || "";
      fields.account.value = "";
      fields.account.focus();
    };
    byId("beneficiary-form-heading").textContent = "Change bank details";
    byId("save-beneficiary").textContent = "Review bank details";
    byId("beneficiary-save-rule").hidden = true;
    byId("cancel-payout-link").hidden = false;
    byId("cancel-payout-link").onclick = () => { card.hidden = true; };
  }

  onForm("beneficiary-form", async (data) => {
    if (bankIssue) throw new Error(bankIssue);
    let owner;
    if (bankProvider) {
      const result = await api("/beneficiaries/resolve", "POST", { account: data.account, bankCode: data.bankCode });
      owner = result.accountName;
      data.accountNameConfirmed = owner;
    }
    if (selected || bankProvider) {
      const review = element("div");
      const details = element("dl");
      details.append(...descriptionList([
        ["Beneficiary", data.name], ["Bank", bankProvider ? banks.find((bank) => bank.code === data.bankCode)?.name : data.bank],
        ["Account", "••••••" + data.account.slice(-4)], ["Account name", owner]
      ]));
      review.append(details);
      if (selected?.rule?.active) review.append(element("p", "Changing bank details pauses the linked split rule until you review and activate it again."));
      if (!await confirmReview("Confirm bank details", review, "Confirm and save")) return;
    }
    if (selected) data.confirmAccountChange = true;
    const item = await api(path, selected ? "PATCH" : "POST", data);
    const next = data.action === "rule" ? "/pages/split-rules.html?beneficiary=" : "/pages/beneficiaries.html?id=";
    afterSave(selected ? "Bank details updated." : "Beneficiary saved.", next + encodeURIComponent(item.id));
  });
}

function showDetail(item, path) {
  byId("beneficiary-detail").hidden = false;
  byId("beneficiary-detail-title").textContent = item.name;
  byId("beneficiary-details").append(...descriptionList([
    ["Category", item.category], ["Bank", item.bank], ["Account number", item.account], ["Account name", item.accountName],
    ["Payment narration", item.narration], ["Added", item.createdAt ? new Date(item.createdAt).toLocaleDateString("en-NG") : null],
    ["Linked rule", item.rule ? item.rule.name + " · " + item.rule.status : null]
  ]));
  byId("beneficiary-rule").append(ruleLink("beneficiary", item.id, item.rule));
  showActivity("beneficiary-activity", item.activity, "beneficiaryId", item.id, "No transfers yet.");
  const fields = byId("beneficiary-edit-form").elements;
  fields.name.value = item.name;
  fields.category.value = item.category;
  fields.narration.value = item.narration;
  onForm("beneficiary-edit-form", async (data) => {
    await api(path, "PATCH", data);
    afterSave("Beneficiary updated.");
  });
  const remove = byId("delete-beneficiary");
  remove.onclick = async () => {
    if (!window.confirm("Delete " + item.name + " and its split rule? Existing transfers stay in your history.")) return;
    remove.disabled = true;
    try {
      await api(path, "DELETE");
      afterSave("Beneficiary deleted.", "/pages/beneficiaries.html");
    } catch (error) {
      feedback(error.message, true);
      remove.disabled = false;
    }
  };
}
