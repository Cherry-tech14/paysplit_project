import { afterSave, api, byId, confirmReview, descriptionList, element, money, onForm, operationReference } from "./api.js";
import { statusLabel } from "./transactions.js";
import { icon } from "./ui.js";

export async function showWallets(state) {
  const id = new URLSearchParams(location.search).get("id");
  let selected = id ? await api("/wallets/" + encodeURIComponent(id)) : null;
  let creating = !selected;
  const cards = byId("wallet-cards");
  cards.replaceChildren();
  for (const [index, item] of state.wallets.entries()) {
    const card = element("article");
    card.className = "wallet-card";
    card.dataset.tone = /emergency/i.test(item.category) ? "red" : /invest/i.test(item.category) ? "purple" : index % 2 ? "blue" : "green";
    const head = element("div");
    head.className = "wallet-card-head";
    const badge = element("span");
    badge.className = "wallet-card-icon";
    badge.append(icon("wallet"));
    const copy = element("div");
    copy.className = "wallet-card-copy";
    copy.append(element("strong", item.name), element("small", item.category));
    const figure = element("strong", money(item.balance));
    figure.className = "wallet-card-amount";
    head.append(badge, copy, figure);
    const percent = item.target ? Math.min(100, item.balance / item.target * 100) : 0;
    const meta = element("div");
    meta.className = "wallet-card-meta";
    meta.append(element("span", item.target ? "Target: " + money(item.target) : "No target set"), element("span", Math.round(percent) + "%"));
    const track = element("div");
    track.className = "wallet-progress";
    const fill = element("span");
    fill.style.width = percent + "%";
    track.append(fill);
    const foot = element("div");
    foot.className = "wallet-card-foot";
    foot.append(element("span", "Salary destination"));
    const open = element("a", "View wallet →");
    open.href = "/pages/wallets.html?id=" + encodeURIComponent(item.id);
    foot.append(open);
    card.append(head, meta, track, foot);
    cards.append(card);
  }
  if (!state.wallets.length) {
    const empty = element("div", "No Wallets yet. Create your first wallet to start partitioning salary.");
    empty.className = "empty-state destination-empty";
    cards.append(empty);
  }
  const activity = byId("all-wallet-activity");
  activity.replaceChildren();
  const rows = state.transactions.filter((item) => item.walletId || item.kind === "wallet_allocation" || item.kind === "salary_received").slice(0, 10);
  for (const item of rows) {
    const row = element("a");
    row.className = "wallet-activity-row";
    row.href = "/pages/transactions.html?" + new URLSearchParams({ id: item.id });
    const ref = element("span", item.providerReference || item.reference || "—");
    ref.className = "history-reference";
    const destination = element("span");
    destination.className = "history-destination";
    const symbol = element("span");
    symbol.className = "movement-icon";
    symbol.append(icon(item.kind === "salary_received" ? "bank" : "wallet"));
    destination.append(symbol, element("span", item.destination || item.description));
    const category = element("span", item.category || "Salary");
    category.className = "history-category";
    const date = element("span", new Date(item.createdAt).toLocaleString("en-NG", { day: "numeric", month: "short",
      year: "numeric", hour: "numeric", minute: "2-digit", timeZone: "Africa/Lagos" }));
    date.className = "history-date";
    const stateCell = element("span");
    const badge = element("span", statusLabel(item));
    badge.className = "badge";
    badge.dataset.status = item.status;
    stateCell.append(badge);
    const amount = element("strong", money(item.amount));
    amount.className = "history-amount";
    row.append(ref, destination, category, date, stateCell, amount);
    activity.append(row);
  }
  if (!rows.length) {
    const empty = element("p", "No Wallet activity yet.");
    empty.className = "destination-empty-note";
    activity.append(empty);
  }
  const dialog = byId("wallet-editor");
  const close = dialog.querySelector(".sheet-close");
  if (close) close.onclick = () => dialog.close();
  const fields = byId("wallet-form").elements;
  let editingId = null;
  function openCreate() {
    editingId = null;
    creating = true;
    dialog.querySelector("form").reset();
    fields.category.value = "Savings";
    byId("wallet-title").textContent = "Create New Wallet";
    byId("wallet-editor-copy").textContent = "Set aside money for a goal and track its progress.";
    byId("wallet-save-rule").hidden = false;
    dialog.showModal();
  }
  function openEdit() {
    if (!selected) return;
    editingId = selected.id;
    creating = false;
    byId("wallet-title").textContent = "Edit Wallet";
    byId("wallet-editor-copy").textContent = "Update the name, category, target, or description.";
    fields.name.value = selected.name;
    fields.category.value = selected.category;
    fields.target.value = selected.target ?? "";
    fields.description.value = selected.description;
    byId("wallet-save-rule").hidden = true;
    dialog.showModal();
  }
  byId("new-wallet").onclick = openCreate;
  if (selected) {
    creating = false;
    renderWalletDetail(state, selected, id);
    showReturns(state, selected);
    byId("edit-wallet").onclick = openEdit;
    if (location.hash === "#manage-wallet") openEdit();
  } else if (location.hash === "#manage-wallet") {
    openCreate();
  }
  onForm("wallet-form", async (data) => {
    const editing = Boolean(editingId && !creating);
    const path = editing ? "/wallets/" + encodeURIComponent(editingId) : "/wallets";
    const result = await api(path, editing ? "PATCH" : "POST", data);
    const next = data.action === "rule"
      ? "/pages/split-rules.html?wallet=" + encodeURIComponent(result.id)
      : "/pages/wallets.html?id=" + encodeURIComponent(result.id);
    afterSave(editing ? "Wallet updated." : "Wallet created.", next);
  });
}

function renderWalletDetail(state, wallet, id) {
  byId("overview-head").hidden = true;
  document.querySelector(".destination-tabs").hidden = true;
  byId("wallet-overview").hidden = true;
  byId("wallet-detail-page").hidden = false;
  byId("wallet-detail-title").textContent = wallet.name;
  byId("wallet-detail-description").textContent = wallet.description || wallet.category;
  byId("wallet-detail-balance").textContent = money(wallet.balance);
  byId("wallet-detail-allocated").textContent = money(wallet.allocated);
  byId("wallet-detail-returned").textContent = money(wallet.returned);
  byId("wallet-detail-target").textContent = wallet.target === null ? "No target" : money(wallet.target);
  const progress = byId("wallet-detail-progress");
  if (wallet.target === null) {
    progress.hidden = true;
    byId("wallet-detail-progress-label").textContent = "No target set";
  } else {
    const percent = Math.min(100, Math.round(wallet.balance / wallet.target * 100));
    byId("wallet-detail-progress-label").textContent = percent + "% funded · " + money(wallet.balance) + " of " + money(wallet.target);
    progress.hidden = false;
    progress.max = wallet.target;
    progress.value = Math.min(wallet.balance, wallet.target);
  }

  const rule = wallet.rule;
  byId("wallet-detail-rule-name").textContent = rule ? rule.name : "No split rule yet";
  byId("wallet-detail-rule-status").textContent = rule
    ? rule.destination + " · " + rule.status : "Create a rule to route part of each salary here.";
  const ruleAction = byId("wallet-detail-rule-link");
  ruleAction.textContent = rule ? "Edit split rule" : "Create split rule";
  ruleAction.href = rule ? "/pages/split-rules.html?rule=" + encodeURIComponent(rule.id)
    : "/pages/split-rules.html?wallet=" + encodeURIComponent(id);

  const history = byId("wallet-history-list");
  history.replaceChildren();
  for (const item of wallet.activity) {
    const row = element("a");
    row.className = "wallet-activity-row";
    row.href = "/pages/transactions.html?" + new URLSearchParams({ id: item.id, walletId: id });
    const reference = element("span", item.providerReference || item.reference || "—");
    reference.className = "history-reference";
    const destination = element("span", item.destination || item.description);
    destination.className = "history-destination";
    const category = element("span", item.category || "Salary");
    category.className = "history-category";
    const date = element("span", new Date(item.createdAt).toLocaleString("en-NG", { day: "numeric", month: "short",
      year: "numeric", hour: "numeric", minute: "2-digit", timeZone: "Africa/Lagos" }));
    date.className = "history-date";
    const stateCell = element("span");
    const badge = element("span", statusLabel(item));
    badge.className = "badge";
    badge.dataset.status = item.status;
    stateCell.append(badge);
    const amount = element("strong", money(item.amount));
    amount.className = "history-amount";
    row.append(reference, destination, category, date, stateCell, amount);
    history.append(row);
  }
  if (!wallet.activity.length) {
    const empty = element("p", "No Wallet activity yet.");
    empty.className = "destination-empty-note";
    history.append(empty);
  }
  const link = byId("wallet-history-link");
  link.href = "/pages/transactions.html?walletId=" + encodeURIComponent(id);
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
