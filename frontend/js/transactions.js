import { afterSave, api, byId, downloadFile, element, feedback, listRow, money } from "./api.js";

function statusLabel(item) {
  if (item.type === "transfer" && !item.payoutReference && item.ruleType !== "savings") return "Recorded locally";
  return {
    completed: "Completed", pending: "Pending", retrying: "Retrying", approval_required: "Awaiting approval",
    partial: "Partially completed", failed: "Failed", reversed: "Reversed"
  }[item.status] || item.status;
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

export function renderTransactions(rows, onDetails = null, savings = false, empty = "No activity to show yet.") {
  const body = byId("activities");
  body.replaceChildren();
  for (const item of rows) {
    const row = element("tr");
    const details = element("td");
    if (onDetails) {
      const button = element("button", item.description);
      button.type = "button";
      button.setAttribute("aria-label", item.description + ", " + money(item.amount) + ", view details");
      button.onclick = () => onDetails(item).catch((error) => feedback(error.message, true));
      details.append(button);
    } else {
      details.textContent = item.description;
    }
    if (item.destination) details.append(element("small", item.destination));
    if (item.payoutMessage) details.append(element("small", item.payoutMessage));
    row.append(element("td", new Date(item.createdAt).toLocaleDateString()), details,
               element("td", money(savings ? Math.abs(item.amount) : item.amount)), element("td", statusLabel(item)));
    body.append(row);
  }
  if (!rows.length) {
    const row = element("tr");
    const cell = element("td", empty);
    cell.colSpan = 4;
    row.append(cell);
    body.append(row);
  }
}

export function showTransactions(state) {
  const statementEntries = state.transactions.filter((item) => item.type !== "transfer");
  byId("print").onclick = () => {
    document.body.classList.add("printing-statement");
    renderTransactions(statementEntries);
    window.print();
  };
  window.addEventListener("afterprint", () => {
    const printingStatement = document.body.classList.contains("printing-statement");
    document.body.classList.remove("printing-receipt", "printing-statement");
    if (printingStatement) renderPage();
  });
  byId("download-statement").onclick = () => {
    downloadCsv("paysplit-statement.csv", ["Date (UTC)", "Description", "Reference", "Amount (NGN)", "Status"],
      statementEntries.map((item) => [item.createdAt, item.description, item.reference || item.id, item.amount, statusLabel(item)]));
  };
  const refresh = byId("refresh-payouts");
  refresh.hidden = state.features.payments !== "paystack-test" || !state.transactions.some((row) => row.payoutReference);
  refresh.onclick = async () => {
    refresh.disabled = true;
    try {
      await api("/payouts/refresh", "POST");
      afterSave("Paystack payout statuses updated.");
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
    const allocated = result.allocations.filter((item) => !["failed", "reversed"].includes(item.status))
      .reduce((total, item) => total - item.amountMinor, 0) / 100;
    byId("receipt-detail").textContent = [result.split.cycle, statusLabel(result.split), money(allocated)].join(" · ");
    byId("allocations").replaceChildren(...result.allocations.map(
      (item) => listRow(item.description, [item.destination, statusLabel(item), item.payoutMessage].filter(Boolean).join(" · "),
                        money(-item.amount))
    ));
    byId("receipt").hidden = false;
    byId("download-receipt").onclick = () => {
      downloadCsv("paysplit-receipt-" + id + ".csv",
        ["Pay cycle", "Allocation", "Destination", "Amount (NGN)", "Status", "Paystack reference"],
        result.allocations.map((item) => [
          result.split.cycle, item.description, item.destination, -item.amount, statusLabel(item), item.payoutReference
        ]));
    };
    byId("print-receipt").onclick = () => {
      document.body.classList.add("printing-receipt");
      window.print();
    };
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
  async function showDetails(item) {
    if (item.type === "split") return receipt(item.id);
    byId("transaction-title").textContent = item.description;
    const fields = [
      ["Date", new Date(item.createdAt).toLocaleString()], ["Amount", money(item.amount)], ["Status", statusLabel(item)],
      ["Reference", item.payoutReference || item.reference || item.id],
      ["Destination", item.destination], ["Payout status detail", item.payoutMessage],
    ];
    byId("transaction-details").replaceChildren(...fields.filter(([, value]) => value)
      .flatMap(([label, value]) => [element("dt", label), element("dd", value)]));
    const splitLink = byId("transaction-split-link");
    splitLink.hidden = !item.splitId;
    if (item.splitId) splitLink.href = "/pages/transactions.html?split=" + encodeURIComponent(item.splitId);
    dialog.showModal();
  }

  const filters = byId("transaction-filters");
  const previous = byId("transactions-previous");
  const next = byId("transactions-next");
  const pageSize = 20;
  let page = 0;
  function renderPage() {
    const query = filters.elements.query.value.trim().toLowerCase();
    const status = filters.elements.status.value;
    const matches = state.transactions.filter((item) => (!status || item.status === status) && (
      !query || [item.description, item.destination, item.reference, item.payoutReference, item.cycle, item.id]
        .some((value) => value?.toLowerCase().includes(query))
    ));
    const pages = Math.max(1, Math.ceil(matches.length / pageSize));
    renderTransactions(matches.slice(page * pageSize, (page + 1) * pageSize), showDetails, false,
      state.transactions.length ? "No transactions match your filters." : "No activity to show yet.");
    byId("transaction-pagination").hidden = pages === 1;
    previous.disabled = page === 0;
    next.disabled = page + 1 === pages;
    byId("transactions-page").textContent = "Page " + (page + 1) + " of " + pages;
  }
  filters.hidden = !state.transactions.length;
  filters.addEventListener("submit", (event) => event.preventDefault());
  filters.addEventListener("input", () => {
    page = 0;
    renderPage();
  });
  previous.onclick = () => { page -= 1; renderPage(); };
  next.onclick = () => { page += 1; renderPage(); };
  renderPage();
  const requestedSplit = new URLSearchParams(location.search).get("split");
  if (requestedSplit) receipt(requestedSplit).catch((error) => feedback(error.message, true));
}
