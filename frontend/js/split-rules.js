import { afterSave, api, byId, confirmReview, descriptionList, element, feedback, listRow, money, onForm } from "./api.js";
import { renderSplitHistory, showExpectedDate, showRunNow } from "./salary.js";
import { showActivity } from "./transactions.js";
import { emptyState, selectSegment } from "./ui.js";

const ruleTypes = { fixed: "Fixed Amount", percent: "Percentage", savings: "Fixed Amount" };
const amountOf = (rule) => rule.type === "percent" ? rule.value + "%" : money(rule.value);
const statusOf = (rule, kyc) => ({ archived: "Archived", active: kyc ? "Active" : "Verification required", paused: "Paused", draft: "Draft" })[rule.status];
const rulesPage = "/pages/split-rules.html";
const ruleUrl = (parameter, id) => rulesPage + "?" + new URLSearchParams({ [parameter]: id });

export function renderRules(rules, editable = false, kyc = true) {
  const list = byId("rule-list");
  list.replaceChildren();
  for (const rule of rules) {
    const status = statusOf(rule, kyc);
    const destination = rule.destination !== rule.name ? rule.destination
      : [rule.category, rule.walletId ? "Wallet" : rule.beneficiaryId ? "Beneficiary" : ""].filter(Boolean).join(" ");
    const detail = [destination, editable ? amountOf(rule) : ruleTypes[rule.type], "Priority " + rule.priority, status].filter(Boolean).join(" · ");
    if (!editable) {
      list.append(listRow(rule.name, detail, amountOf(rule)));
      continue;
    }
    const row = element("li");
    const link = element("a");
    link.href = ruleUrl("rule", rule.id);
    link.className = "rule-row-link";
    const title = element("span");
    title.className = "rule-name";
    title.append(element("strong", rule.name), element("small", rule.category || status));
    const destinationName = element("span", destination || "—");
    destinationName.className = "rule-destination";
    const method = element("span", amountOf(rule));
    method.className = "rule-method";
    const priority = element("span", "Priority " + rule.priority);
    priority.className = "rule-priority";
    const allocated = element("span", rule.status === "active" ? amountOf(rule) : "—");
    allocated.className = "rule-allocated";
    const arrow = element("span", "⋯");
    arrow.className = "rule-action";
    link.append(title, destinationName, method, priority, allocated, arrow);
    row.append(link);
    list.append(row);
  }
  if (!list.children.length) {
    const row = element("li");
    if (editable) row.append(emptyState("No matching split rules yet"));
    else row.textContent = "No active rules yet.";
    list.append(row);
  }
}

function allocationSummary(state) {
  const receipt = state.splitHistory.find((item) => item.salaryAmount > 0 && Number.isFinite(item.remaining));
  const salary = receipt?.salaryAmount || 0;
  const allocated = (receipt?.walletAllocated || 0) + (receipt?.beneficiaryTransferred || 0) + (receipt?.simulated || 0);
  const remaining = receipt?.remaining || 0;
  byId("allocation-percent").textContent = (salary ? Math.round(100 * allocated / salary) : 0) + "% of Salary";
  for (const [id, value] of Object.entries({ salary, total: allocated, remainder: remaining, unallocated: remaining })) {
    byId("allocation-" + id).textContent = money(value).replace(/\.00$/, "");
  }
  const note = byId("allocation-note");
  if (!receipt) {
    note.textContent = "Your allocation breakdown will appear after your first salary split.";
    return;
  }
  const notes = ["Last split · " + receipt.split.cycle];
  if (receipt.pending) notes.push(money(receipt.pending) + " pending");
  if (receipt.simulated) notes.push(money(receipt.simulated) + " simulated");
  note.textContent = notes.join(" · ");
  const colors = ["#33a7f5", "#12c9ca", "#173c57", "#2451a2", "#117983"];
  const parts = state.transactions.filter((row) => row.splitId === receipt.split.id && row.type === "transfer" && row.status === "completed"
    && (row.walletId || row.payoutReference)).map((row) => ({ name: row.destination || row.description, amount: Math.abs(row.amountMinor) / 100 }));
  if (receipt.pending) parts.push({ name: "Pending", amount: receipt.pending, color: "#b98220" });
  if (receipt.simulated) parts.push({ name: "Simulated", amount: receipt.simulated, color: "#8d76a6" });
  if (remaining) parts.push({ name: "Salary remainder", amount: remaining, color: "var(--line)", remainder: true });
  for (const [index, part] of parts.entries()) {
    const color = part.color || colors[index % colors.length];
    if (!part.remainder) {
      const segment = element("span");
      segment.style.width = Math.min(100, part.amount / salary * 100) + "%";
      segment.style.backgroundColor = color;
      byId("allocation-bar").append(segment);
    }
    const item = element("li", part.name);
    const dot = element("i");
    dot.style.backgroundColor = color;
    item.prepend(dot);
    item.title = money(part.amount);
    byId("allocation-key").append(item);
  }
}

async function showRuleDetail(rule, state) {
  byId("rule-overview").hidden = true;
  byId("rule-detail").hidden = false;
  document.querySelector(".home-dock").hidden = true;
  byId("detail-method").textContent = ruleTypes[rule.type];
  byId("detail-value").textContent = amountOf(rule);
  byId("detail-status").textContent = statusOf(rule, state.kyc);
  byId("detail-status").dataset.status = rule.status;
  byId("rule-detail-fields").replaceChildren(...descriptionList([
    ["Rule Name", rule.name], ["Destination", rule.destination], ["Priority", rule.priority], ["Method", ruleTypes[rule.type]]
  ]));
  const edit = byId("detail-edit");
  edit.href = ruleUrl("edit", rule.id) + "#edit-rule";
  edit.textContent = rule.status === "paused" ? "Edit or resume" : "Edit";
  edit.hidden = Boolean(rule.archived);
  const pause = byId("detail-pause");
  pause.hidden = !rule.active || Boolean(rule.archived);
  const remove = byId("detail-delete");
  async function change(button, deleting) {
    if (!window.confirm((deleting ? "Delete" : "Pause") + " the split rule for " + rule.destination + "?")) return;
    button.disabled = true;
    try {
      await api("/rules/" + encodeURIComponent(rule.id), deleting ? "DELETE" : "PATCH", deleting ? undefined : { active: false });
      afterSave(deleting ? "Rule deleted." : "Rule paused.", deleting ? rulesPage : ruleUrl("rule", rule.id));
    } catch (error) {
      feedback(error.message, true);
      button.disabled = false;
    }
  }
  pause.onclick = () => change(pause, false);
  remove.onclick = () => change(remove, true);
  const detail = await api("/rules/" + encodeURIComponent(rule.id));
  showActivity("rule-activity", detail.activity, "ruleId", rule.id, "This rule has no recorded executions yet.");
}

export async function showSplitRules(state) {
  const query = new URLSearchParams(location.search);
  const selectedRule = state.rules.find((rule) => rule.id === query.get("rule"));
  if (selectedRule) return showRuleDetail(selectedRule, state);
  const filter = byId("rule-filter");
  function showFiltered(value) {
    selectSegment(filter, value);
    renderRules(state.rules.filter((rule) => !value || rule.status === value), true, state.kyc);
  }
  filter.onclick = (event) => {
    if (event.target.matches("button[value]")) showFiltered(event.target.value);
  };
  showFiltered("");
  filter.inert = false;
  allocationSummary(state);
  showRunNow(state);
  showExpectedDate(state.salary);
  setupRuleEditor(state, query);
  await loadSplitHistory();
}

function setupRuleEditor(state, query) {
  const destinations = state.wallets.map((item) => ({ ...item, key: "wallet" }))
    .concat(state.beneficiaries.map((item) => ({ ...item, key: "beneficiary" })));
  const rules = state.rules.filter((rule) => !rule.archived);
  const ruleFor = (item) => rules.find((rule) => rule[item.key + "Id"] === item.id);
  const specified = destinations.find((item) => query.get(item.key) === item.id);
  const editing = rules.find((rule) => rule.id === query.get("edit")) || (specified && ruleFor(specified));
  const selected = specified || (editing && destinations.find((item) => editing[item.key + "Id"] === item.id));
  const choices = destinations.filter((item) => item === selected || !ruleFor(item));
  const specifiedNext = specified
    ? (specified.key === "wallet" ? "/pages/wallets.html?id=" : "/pages/beneficiaries.html?id=") + encodeURIComponent(specified.id)
    : null;
  let next = specifiedNext || (editing ? ruleUrl("rule", editing.id) : rulesPage);
  const editor = byId("edit-rule");
  const picker = byId("destination-picker");
  const success = byId("rule-success");
  let saved = false;
  byId("add-rule").disabled = false;
  byId("add-rule").onclick = () => editor.showModal();
  for (const dialog of [editor, picker]) dialog.querySelector(".sheet-close").onclick = () => dialog.close();
  editor.onclose = () => {
    if (!saved && (editing || specified || location.hash === "#edit-rule")) location.replace(next);
  };
  if (editing || specified || location.hash === "#edit-rule") editor.showModal();
  const form = byId("rule-form");
  if (!choices.length && !editing) {
    form.hidden = true;
    byId("rule-empty").hidden = false;
    return;
  }

  const fields = form.elements;
  let destination = selected || null;
  const pickButton = byId("pick-destination");
  fields.destinationType.value = selected?.key || choices[0]?.key || "wallet";
  const fixedDestination = Boolean(editing);
  for (const radio of fields.destinationType) {
    radio.disabled = fixedDestination;
    radio.onchange = () => {
      if (!specified) {
        destination = null;
        updateDestination();
        return;
      }
      const restored = fields.destinationType.value === specified.key;
      destination = restored ? selected : null;
      next = restored ? specifiedNext : rulesPage;
      byId("rule-form-title").textContent = restored
        ? "Create a rule for " + specified.name
        : "Create Split Rule";
      if (!restored && fields.name.value === specified.name) fields.name.value = "";
      if (restored && !fields.name.value) fields.name.value = specified.name;
      updateDestination();
    };
  }
  pickButton.disabled = fixedDestination;
  if (editing) {
    byId("rule-form-title").textContent = "Edit Split Rule";
    fields.type.value = editing.type === "savings" ? "fixed" : editing.type;
    fields.value.value = editing.value;
    fields.priority.value = Math.min(editing.priority, 10);
    fields.name.value = editing.name;
    if (editing.status !== "draft") byId("save-rule-draft").textContent = "Save as paused";
  } else if (specified) {
    byId("rule-form-title").textContent = "Create a rule for " + specified.name;
    fields.name.value = specified.name;
  }
  function updateValueLabel() {
    const percent = fields.type.value === "percent";
    fields.value.placeholder = byId("value-label").textContent = percent ? "Percentage of salary" : "Amount in naira";
    if (percent) fields.value.max = "100";
    else fields.value.removeAttribute("max");
  }
  fields.type.onchange = updateValueLabel;
  updateValueLabel();

  const destinationType = () => fields.destinationType.value === "beneficiary" ? "Beneficiary" : "Wallet";
  function updateDestination() {
    fields.destination.value = destination ? destination.key + ":" + destination.id : "";
    byId("destination-label").textContent = "Select " + destinationType() + " *";
    pickButton.textContent = destination?.name || editing?.destination || "Select";
    const message = !state.kyc ? "Complete verification before activating a financial rule."
      : state.salary.account?.status !== "active" ? "Set up your salary account before activating a rule."
      : destination?.key === "beneficiary" && state.salary.provider === "paystack" && !destination.payoutLinked
        ? "Confirm this Beneficiary’s bank account before activation."
        : editing && !destination ? "Create a rule for a saved destination to activate it." : "";
    byId("rule-activation-message").hidden = !message;
    byId("rule-activation-message").textContent = message;
    byId("activate-rule").hidden = Boolean(message);
  }
  updateDestination();
  pickButton.onclick = () => {
    byId("picker-title").textContent = "Choose " + destinationType();
    const list = byId("picker-list");
    list.replaceChildren();
    const wallet = fields.destinationType.value === "wallet";
    for (const item of choices.filter((item) => item.key === fields.destinationType.value)) {
      const button = element("button");
      button.type = "button";
      if (wallet) button.append(element("i"));
      const title = element("span", item.name);
      if (!wallet) title.append(element("small", item.bank || item.category));
      const arrow = element("span");
      arrow.className = "chevron";
      button.append(title, arrow);
      button.onclick = () => {
        destination = item;
        if (!fields.name.value) fields.name.value = item.name;
        updateDestination();
        picker.close();
      };
      list.append(button);
    }
    if (!list.children.length) {
      const link = element("a", wallet ? "Create a Wallet" : "Add a Beneficiary");
      link.href = wallet ? "/pages/wallets.html" : "/pages/beneficiaries.html";
      list.append(element("p", "Every rule needs its own saved destination."), link);
    }
    picker.showModal();
  };

  onForm("rule-form", async (data) => {
    if (!destination && !editing) { pickButton.focus(); throw new Error("Choose a saved destination for the rule."); }
    const active = data.action === "activate";
    const values = { name: data.name, type: data.type, value: data.value, priority: data.priority, active };
    if (active) {
      if (!destination) throw new Error("Choose a saved destination for the rule.");
      const review = element("dl");
      review.append(...descriptionList([
        ["Name", data.name], ["Destination", destination.name], ["Category", destination.category],
        ["Method", ruleTypes[data.type]], ["Value", data.type === "percent" ? data.value + "%" : money(Number(data.value))],
        ["Priority", data.priority]
      ]));
      if (!await confirmReview("Review split rule", review, "Confirm activation")) return;
      values.confirmActivation = true;
    }
    if (editing) {
      await api("/rules/" + encodeURIComponent(editing.id), "PATCH", values);
      afterSave(active ? "Rule activated." : editing.status === "active" ? "Rule paused." : "Rule saved.", next);
      return;
    }
    await api("/rules", "POST", { ...values, [destination.key + "Id"]: destination.id });
    saved = true;
    editor.close();
    byId("rule-success-note").textContent = active ? "Your split rule is active." : "Your split rule was saved as a draft.";
    byId("rule-success-back").href = next;
    success.onclose = () => location.replace(next);
    success.showModal();
  });
}

async function loadSplitHistory() {
  let page = 1;
  async function show(next) {
    const result = await api("/splits?page=" + next);
    page = next;
    renderSplitHistory(byId("split-history-list"), result.splits);
    byId("split-pagination").hidden = page === 1 && !result.hasMore;
    byId("split-page").textContent = "Page " + page;
    byId("split-previous").disabled = page === 1;
    byId("split-next").disabled = !result.hasMore;
  }
  byId("split-previous").onclick = () => show(page - 1).catch((error) => feedback(error.message, true));
  byId("split-next").onclick = () => show(page + 1).catch((error) => feedback(error.message, true));
  await show(page);
}
