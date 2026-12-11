import { afterSave, api, byId, confirmReview, descriptionList, element, listRow, money, onForm, operationReference, ruleLink } from "./api.js";
import { showActivity } from "./transactions.js";

export async function showWallets(state) {
  const id = new URLSearchParams(location.search).get("id");
  const selected = id ? await api("/wallets/" + encodeURIComponent(id)) : null;
  const list = byId("wallet-list");
  for (const item of state.wallets) {
    const row = listRow(item.name, item.category, money(item.balance));
    const detail = element("a", "View");
    detail.href = "/pages/wallets.html?id=" + encodeURIComponent(item.id) + "#manage-wallet";
    detail.setAttribute("aria-label", "View " + item.name);
    row.append(detail);
    list.append(row);
  }
  if (!list.children.length) list.append(element("li", "No Wallets created yet."));
  const fields = byId("wallet-form").elements;
  fields.category.value = "Savings";
  if (selected) {
    const rule = selected.rule;
    byId("wallet-title").textContent = selected.name;
    byId("wallet-detail").hidden = false;
    byId("wallet-balance").textContent = money(selected.balance);
    byId("wallet-category").textContent = selected.category;
    byId("wallet-description").textContent = selected.description;
    byId("wallet-rule").append(ruleLink("wallet", id, rule));
    byId("wallet-totals").append(...descriptionList([
      ["Available balance", money(selected.balance)], ["Total allocated", money(selected.allocated)],
      ["Returned to salary account", money(selected.returned)], ["Pending", selected.pending ? money(selected.pending) : null],
      ["Current rule", rule ? rule.name + " · " + rule.status : null]
    ]));
    showActivity("wallet-activity", selected.activity, "walletId", id, "No Wallet activity yet.");
    if (selected.target !== null) {
      const target = byId("wallet-target");
      target.hidden = false;
      target.textContent = money(selected.balance) + " of " + money(selected.target) +
        (selected.balance >= selected.target ? " · Target reached" : "");
      const progress = byId("wallet-progress");
      progress.hidden = false;
      progress.max = selected.target;
      progress.value = Math.min(selected.balance, selected.target);
    }
    fields.name.value = selected.name;
    fields.category.value = selected.category;
    fields.target.value = selected.target ?? "";
    fields.description.value = selected.description;
    byId("wallet-save-rule").hidden = true;
    showReturns(state, selected);
  }
  onForm("wallet-form", async (data) => {
    const path = selected ? "/wallets/" + encodeURIComponent(id) : "/wallets";
    const result = await api(path, selected ? "PATCH" : "POST", data);
    const next = data.action === "rule"
      ? "/pages/split-rules.html?wallet=" + encodeURIComponent(result.id)
      : "/pages/wallets.html?id=" + encodeURIComponent(result.id) + "#manage-wallet";
    afterSave(selected ? "Wallet updated." : "Wallet created.", next);
  });
}

function showReturns(state, wallet) {
  const form = byId("wallet-return-form");
  byId("return-wallet").hidden = false;
  if (!state.kyc || state.salary.account?.status !== "active" || state.salary.account.provider !== state.salary.provider) {
    byId("return-wallet-status").textContent = "Complete verification and activate your salary account to return funds.";
    return;
  }
  if (!state.salary.walletReturnSupported) {
    byId("return-wallet-status").textContent = "Your salary account provider has not enabled Wallet returns.";
    return;
  }
  if (wallet.balance <= 0) {
    byId("return-wallet-status").textContent = "This Wallet has no available funds.";
    return;
  }
  const key = "paysplit_wallet_return_" + state.user.id + "_" + wallet.id;
  form.hidden = false;
  form.elements.amount.max = wallet.balance;
  onForm("wallet-return-form", async ({ amount }) => {
    const review = element("dl");
    review.append(...descriptionList([
      ["Source Wallet", wallet.name], ["Destination salary account", state.salary.account.accountNumber],
      ["Amount", money(Number(amount))], ["Fee", money(0)]
    ]));
    if (!await confirmReview("Review Wallet return", review, "Confirm move")) return;
    const reference = operationReference(key, Number(amount).toFixed(2));
    await api("/wallets/return", "POST", { walletId: wallet.id, amount, reference, confirmed: true });
    sessionStorage.removeItem(key);
    afterSave(money(Number(amount)) + " returned to your salary account.");
  });
}
