import { api, byId, element, feedback, listRow, money } from "./api.js";

export function renderTransactions(rows, receipt = null, savings = false) {
  const body = byId("activities");
  body.replaceChildren();
  for (const item of rows) {
    const row = element("tr");
    const details = element("td");
    if (receipt && item.type === "split") {
      const button = element("button", item.description);
      button.onclick = () => receipt(item.id).catch((error) => feedback(error.message, true));
      details.append(button);
    } else {
      details.textContent = item.description;
    }
    if (item.destination) details.append(element("small", item.destination));
    row.append(element("td", new Date(item.createdAt).toLocaleDateString()), details,
               element("td", money(savings ? Math.abs(item.amount) : item.amount)), element("td", item.status));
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

export function showTransactions(state) {
  byId("print").onclick = () => window.print();
  let selected = null;
  async function receipt(id) {
    selected = id;
    const result = await api("/receipts/" + encodeURIComponent(id));
    if (selected !== id) return;
    byId("receipt-detail").textContent = result.split.cycle + " · " + money(-result.split.amount);
    byId("allocations").replaceChildren(...result.allocations.map(
      (item) => listRow(item.description, item.destination, money(-item.amount))
    ));
    byId("receipt").hidden = false;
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
    byId("receipt").scrollIntoView({ block: "nearest" });
  }
  renderTransactions(state.transactions, receipt);
}
