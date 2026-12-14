import { afterSave, api, byId, copyText, descriptionList, downloadFile, element, feedback, listRow, money, onForm } from "./api.js";

import { emptyState, icon, selectSegment } from "./ui.js";

export function statusLabel(item) {
  if (item.kind === "beneficiary_transfer" && item.requestedMinor === null && !item.payoutReference) return "Recorded locally";
  return {
    completed: "Completed", pending: "Pending", retrying: "Retrying", approval_required: "Awaiting approval",
    partial: "Partially completed", failed: "Failed", reversed: "Reversed", skipped: "Skipped", simulated: "Simulated transfer"
  }[item.status] || item.status;
}

const kinds = {
  salary_received: "Salary received", split: "Salary split", wallet_allocation: "Wallet allocation",
  beneficiary_transfer: "Beneficiary transfer", wallet_return: "Wallet return", refund: "Refund"
};

function dateTime(value) {
  return new Date(value).toLocaleString("en-NG", { dateStyle: "medium", timeStyle: "short", timeZone: "Africa/Lagos" });
}

function downloadCsv(filename, header, rows) {
  const cell = (value) => {
    if (typeof value === "number") return value.toFixed(2);
    const text = String(value ?? "");
    const safe = /^[\s\uFEFF]*[=+\-@]/.test(text) ? "'" + text : text;
    return '"' + safe.replaceAll('"', '""') + '"';
  };
  const contents = [header, ...rows].map((row) => row.map(cell).join(",")).join("\r\n");
  downloadFile(filename, "text/csv;charset=utf-8", ["\uFEFF", contents]);
}

export function showActivity(id, rows, field, value, empty) {
  byId(id).hidden = false;
  byId(id + "-link").href = "/pages/transactions.html?" + new URLSearchParams({ [field]: value });
  const list = byId(id + "-list");
  list.replaceChildren();
  for (const item of rows) {
    const row = listRow(item.description, dateTime(item.createdAt) + " · " + statusLabel(item), money(item.amount));
    const view = element("a", "View");
    view.href = "/pages/transactions.html?" + new URLSearchParams({ id: item.id, [field]: value });
    row.append(view);
    list.append(row);
  }
  if (!rows.length) list.append(element("li", empty));
}

export function renderTransactions(rows, variant = "default") {
  const body = byId("activities");
  body.replaceChildren();
  if (variant === "dashboard") {
    for (const item of rows) {
      const row = element("tr");
      const destination = element("td");
      const destinationLine = element("span");
      destinationLine.className = "dashboard-destination";
      const symbol = element("span");
      symbol.className = "movement-icon";
      symbol.dataset.kind = item.kind;
      symbol.append(icon(item.kind === "salary_received" ? "bank" : item.kind === "split" ? "rules" : "send"));
      const link = element("a", item.destination || item.description || "Salary activity");
      link.href = "/pages/transactions.html?" + new URLSearchParams({ id: item.id });
      destinationLine.append(symbol, link);
      destination.append(destinationLine);
      const category = element("td", item.category || kinds[item.kind] || "Salary");
      const date = element("td", new Date(item.createdAt).toLocaleDateString("en-US", {
        month: "short", day: "numeric", year: "numeric", timeZone: "Africa/Lagos",
      }));
      const status = element("td");
      const badge = element("span", statusLabel(item));
      badge.className = "badge";
      badge.dataset.status = item.status;
      status.append(badge);
      const amount = element("td", money(item.amount));
      amount.className = "history-amount";
      row.append(destination, category, date, status, amount);
      body.append(row);
    }
    if (!rows.length) {
      const row = element("tr");
      const cell = element("td", "No activity to show yet.");
      cell.colSpan = 5;
      row.append(cell);
      body.append(row);
    }
    return;
  }
  for (const item of rows) {
    const row = element("tr");
    const details = element("td");
    const link = element("a", item.description);
    link.href = "/pages/transactions.html?" + new URLSearchParams({ id: item.id });
    details.append(link);
    const flow = [item.source, item.destination].filter(Boolean).join(" → ");
    details.append(element("small", [kinds[item.kind], item.category, flow].filter(Boolean).join(" · ")));
    details.append(element("small", item.providerReference || item.reference));
    if (item.payoutMessage || item.outcome) details.append(element("small", item.payoutMessage || item.outcome));
    const cells = [element("td", dateTime(item.createdAt)), details, element("td", money(item.amount)),
      element("td", statusLabel(item))];
    for (const [index, label] of ["Date", "Transaction", "Amount", "Status"].entries()) {
      cells[index].dataset.label = label;
    }
    row.append(...cells);
    body.append(row);
  }
  if (!rows.length) {
    const row = element("tr");
    const cell = element("td", "No activity to show yet.");
    cell.colSpan = 4;
    row.append(cell);
    body.append(row);
  }
}

function renderHistory(rows, onDetails, emptyMessage) {
  const list = byId("history-list");
  list.replaceChildren();
  if (!rows.length) {
    list.append(emptyState(emptyMessage));
    return;
  }
  for (const item of rows) {
    const date = new Date(item.createdAt);
    const row = element("button");
    row.type = "button";
    row.className = "history-row";
    const reference = element("span", item.providerReference || item.reference || "—");
    reference.className = "history-reference";
    const symbol = element("span");
    symbol.className = "movement-icon";
    symbol.dataset.kind = item.kind;
    symbol.append(icon(item.kind === "salary_received" ? "bank" : item.kind === "split" ? "rules" : "send"));
    const name = element("span");
    name.className = "history-destination";
    name.append(symbol, element("span", item.destination || item.description));
    const category = element("span", item.category || kinds[item.kind] || "Salary");
    category.className = "history-category";
    const when = element("span", date.toLocaleString("en-NG", { day: "numeric", month: "short", year: "numeric",
      hour: "numeric", minute: "2-digit", timeZone: "Africa/Lagos" }));
    when.className = "history-date";
    const amount = element("b", money(item.amount));
    amount.className = "history-amount";
    amount.dataset.kind = item.kind;
    const status = element("span", statusLabel(item));
    status.className = "badge";
    status.dataset.status = item.status;
    const state = element("span");
    state.className = "history-status";
    state.append(status);
    row.append(reference, name, category, when, state, amount);
    row.onclick = () => onDetails(item).catch((error) => feedback(error.message, true));
    list.append(row);
  }
}

export async function showTransactions(state) {
  const query = new URLSearchParams(location.search);
  const filters = byId("transaction-filters");
  const choices = { walletId: state.wallets, beneficiaryId: state.beneficiaries };
  for (const [kind, items] of Object.entries(choices)) {
    for (const item of items) {
      const option = element("option", item.name);
      option.value = item.id;
      filters.elements[kind].append(option);
    }
    if (query.has(kind) && !items.some((item) => item.id === query.get(kind))) {
      const option = element("option", "Archived destination");
      option.value = query.get(kind);
      filters.elements[kind].append(option);
    }
  }
  for (const field of Array.from(filters.elements)) {
    if (field.name && query.has(field.name)) field.value = query.get(field.name);
  }
  filters.hidden = false;
  const advanced = byId("advanced-filters");
  const more = byId("more-filters");
  function setAdvanced(open) {
    advanced.hidden = !open;
    more.setAttribute("aria-expanded", String(open));
  }
  setAdvanced([...advanced.querySelectorAll("[name]")].some((item) => item.value));
  more.onclick = () => setAdvanced(advanced.hidden);
  const exportDialog = byId("export-dialog");
  exportDialog.querySelector(".sheet-close").onclick = () => exportDialog.close();
  byId("open-export").onclick = () => {
    const { from, to } = filters.elements;
    byId("export-period").textContent = from.value || to.value
      ? "From " + (from.value || "your first transaction") + " to " + (to.value || "today")
      : "All dates. Choose a date range in More filters to export a shorter period.";
    exportDialog.showModal();
  };
  function statementPath(format) {
    const { from, to } = filters.elements;
    return "/statements/" + format + "?" + new URLSearchParams({ from: from.value, to: to.value });
  }
  setDownload("download-statement-pdf", () => statementPath("pdf"), "paysplit-statement.pdf", "application/pdf");
  setDownload("download-statement", () => statementPath("csv"), "paysplit-statement.csv", "text/csv;charset=utf-8");
  const refresh = byId("refresh-payouts");
  refresh.hidden = !["paystack-test", "hepaid-test"].includes(state.features.payments)
    || !state.transactions.some((row) => row.payoutReference);
  refresh.onclick = async () => {
    refresh.disabled = true;
    try {
      await api("/payouts/refresh", "POST");
      afterSave((state.features.payments === "hepaid-test" ? "HePaid" : "Paystack") + " payout statuses updated.");
    } catch (error) {
      feedback(error.message, true);
    } finally {
      refresh.disabled = false;
    }
  };

  let selected = null;
  async function receipt(id) {
    selected = id;
    const result = await api("/receipts/" + encodeURIComponent(id));
    if (selected !== id) return;
    const figures = [
      result.split.description, result.split.cycle, statusLabel(result.split),
      money(result.walletAllocated) + " allocated to Wallets", money(result.beneficiaryTransferred) + " transferred"
    ];
    if (result.pending) figures.push(money(result.pending) + " pending");
    if (result.simulated) figures.push(money(result.simulated) + " simulated");
    if (result.remaining !== undefined) figures.push(money(result.salaryAmount) + " received", money(result.remaining) + " remaining");
    byId("receipt-detail").textContent = figures.filter(Boolean).join(" · ");
    byId("allocations").replaceChildren(...result.allocations.map((item) => {
      const detail = [item.destination, item.category, item.priority ? "Priority " + item.priority : "",
        item.requestedAmount === null ? "" : money(item.requestedAmount) + " requested",
        item.availableAmount === null || item.status !== "skipped" ? "" : money(item.availableAmount) + " available",
        statusLabel(item), item.payoutMessage, item.outcome].filter(Boolean).join(" · ");
      const row = listRow(item.description, detail, money(-item.amount));
      const link = element("button", "Transaction");
      link.type = "button";
      link.className = "secondary";
      link.onclick = () => showDetails(item).catch((error) => feedback(error.message, true));
      row.append(link);
      return row;
    }));
    byId("receipt").hidden = false;
    byId("download-receipt").onclick = () => downloadCsv("paysplit-receipt-" + id + ".csv",
      ["Pay cycle", "Allocation", "Destination", "Priority", "Requested (NGN)", "Available (NGN)", "Amount (NGN)", "Status", "Outcome", "Provider reference"],
      result.allocations.map((item) => [result.split.cycle, item.description, item.destination, item.priority,
        item.requestedAmount, item.availableAmount, -item.amount, statusLabel(item), item.outcome || item.payoutMessage, item.providerReference]));
    setDownload("download-receipt-pdf", () => "/transaction-receipts/" + encodeURIComponent(id),
      "paysplit-receipt-" + id + ".pdf", "application/pdf");
    const email = byId("email-receipt");
    email.hidden = !state.features.receipts;
    email.onclick = async () => {
      email.disabled = true;
      try {
        await api("/receipts/email", "POST", { splitId: id });
        feedback("Receipt sent to " + state.user.email + ".");
      } catch (error) {
        feedback(error.message, true);
      } finally {
        email.disabled = false;
      }
    };
    byId("receipt-heading").focus();
  }

  const dialog = byId("transaction-detail");
  dialog.querySelector(".back").onclick = () => dialog.close();
  async function showDetails(item) {
    if (item.type === "split") return receipt(item.id);
    byId("transaction-title").textContent = item.description;
    byId("transaction-kind").textContent = kinds[item.kind] || item.type;
    byId("transaction-amount").textContent = money(item.amount);
    byId("transaction-status").textContent = statusLabel(item);
    byId("transaction-status").dataset.status = item.status;
    const fields = [
      ["Settlement reference", item.reference], ["Ledger reference", item.ledgerReference], ["Provider reference", item.providerReference], ["Type", kinds[item.kind]],
      ["Date and time (Nigeria)", dateTime(item.createdAt)], ["Amount", money(item.amount)], ["Status", statusLabel(item)],
      ["Source", item.source], ["Destination", item.destination], ["Category", item.category], ["Split rule reference", item.ruleId],
      ["Salary payment reference", item.salaryPaymentId], ["Priority", item.priority], ["Provider detail", item.payoutMessage],
      ["Allocation outcome", item.outcome], ["Fee reported by provider", item.fee === null ? null : money(item.fee)],
      ["Requested amount", item.requestedAmount === null ? null : money(item.requestedAmount)],
      ["Available at this priority", item.availableAmount === null ? null : money(item.availableAmount)]
    ];
    const mainFields = [
      ["Settlement reference", item.providerReference || item.reference], ["Recipient / Destination", item.destination],
      ["Time stamp", dateTime(item.createdAt)], ["Transaction type", kinds[item.kind]]
    ];
    byId("transaction-details").replaceChildren(...descriptionList(mainFields));
    byId("extra-fields").replaceChildren(...descriptionList(fields.filter(([name]) =>
      !["Settlement reference", "Type", "Status", "Amount", "Date and time (Nigeria)", "Destination"].includes(name))));
    byId("transaction-extra").open = false;
    const splitLink = byId("transaction-split-link");
    splitLink.hidden = !item.splitId;
    if (item.splitId) splitLink.href = "/pages/transactions.html?split=" + encodeURIComponent(item.splitId);
    const hasReceipt = ["completed", "simulated"].includes(item.status);
    byId("download-transaction-pdf").hidden = !hasReceipt;
    byId("copy-transaction-receipt").hidden = !hasReceipt;
    setDownload("download-transaction-pdf", () => "/transaction-receipts/" + encodeURIComponent(item.id),
      "paysplit-receipt-" + item.id + ".pdf", "application/pdf");
    byId("copy-transaction-receipt").onclick = async () => {
      try {
        await copyText(fields.filter(([, value]) => value !== null && value !== undefined && value !== "")
          .map(([label, value]) => label + " " + value).join("\n"));
        dialog.close();
        feedback("Receipt details copied.");
      } catch (error) {
        dialog.close();
        feedback(error.message, true);
      }
    };
    if (!dialog.open) dialog.showModal();
  }

  const previous = byId("transactions-previous");
  const next = byId("transactions-next");
  const pageSize = 20;
  let page = 0;
  let matches = [];
  let tab = "all";
  let request = 0;
  const tabs = byId("history-tabs");
  function renderPage() {
    const pages = Math.max(1, Math.ceil(matches.length / pageSize));
    renderHistory(matches.slice(page * pageSize, (page + 1) * pageSize), showDetails,
      state.transactions.length ? "No transactions match your filters." : "No Transactions Yet");
    byId("transaction-pagination").hidden = pages === 1;
    previous.disabled = page === 0;
    next.disabled = page + 1 === pages;
    byId("transactions-page").textContent = "Page " + (page + 1) + " of " + pages;
  }
  async function load(data) {
    if (query.has("ruleId")) data.ruleId = query.get("ruleId");
    const id = ++request;
    let entries;
    const list = byId("history-list");
    list.setAttribute("aria-busy", "true");
    try {
      entries = await api("/transactions?" + new URLSearchParams(data));
    } catch (error) {
      if (id === request) throw error;
      return;
    } finally {
      if (id === request) list.setAttribute("aria-busy", "false");
    }
    if (id !== request) return;
    matches = entries.filter((item) => tab === "all" || (tab === "wallet"
      ? ["wallet_allocation", "wallet_return"].includes(item.kind) : item.kind === "beneficiary_transfer"));
    page = 0;
    renderPage();
  }
  const search = () => load(Object.fromEntries(new FormData(filters))).catch((error) => feedback(error.message, true));
  let timer;
  filters.elements.query.oninput = () => {
    clearTimeout(timer);
    timer = setTimeout(search, 180);
  };
  tabs.onclick = (event) => {
    const choice = event.target.closest("button[value]");
    if (!choice) return;
    tab = choice.value;
    selectSegment(tabs, tab);
    filters.elements.kind.value = "";
    search();
  };
  filters.elements.kind.onchange = () => {
    tab = "all";
    selectSegment(tabs, tab);
  };
  selectSegment(tabs, tab);
  onForm("transaction-filters", load);
  previous.onclick = () => { page -= 1; renderPage(); };
  next.onclick = () => { page += 1; renderPage(); };
  await load(Object.fromEntries(new FormData(filters)));
  const requestedSplit = query.get("split");
  const requestedEntry = query.get("id");
  if (requestedSplit) await receipt(requestedSplit);
  else if (requestedEntry) await showDetails(await api("/transactions/" + encodeURIComponent(requestedEntry)));
}

function setDownload(id, path, filename, mediaType) {
  const button = byId(id);
  button.onclick = async () => {
    button.disabled = true;
    try {
      const document = await api(path());
      downloadFile(filename, mediaType, [document]);
    } catch (error) {
      feedback(error.message, true);
    } finally {
      button.disabled = false;
    }
  };
}
