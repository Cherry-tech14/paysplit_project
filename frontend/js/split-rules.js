import { afterSave, api, byId, confirmReview, descriptionList, element, feedback, listRow, money, onForm } from "./api.js";
import { renderSplitHistory, showExpectedDate, showRunNow } from "./salary.js";
import { showActivity } from "./transactions.js";

const ruleTypes = { fixed: "Fixed amount", percent: "Percentage", savings: "Fixed amount" };

export function renderRules(rules, editable = false, kyc = true) {
  const list = byId("rule-list");
  list.replaceChildren();
  for (const rule of rules) {
    const amount = rule.type === "percent" ? rule.value + "%" : money(rule.value);
    const status = { archived: "Archived duplicate", active: kyc ? "Active" : "Verification required", paused: "Paused", draft: "Draft" }[rule.status];
    const details = [rule.destination !== rule.name ? "To " + rule.destination : "",
      ruleTypes[rule.type], "Priority " + rule.priority, status].filter(Boolean).join(" · ");
    const row = listRow(rule.name, details, amount);
    if (editable) {
      if (!rule.archived) {
        const edit = element("a", "Edit");
        edit.href = "/pages/split-rules.html?edit=" + encodeURIComponent(rule.id) + "#edit-rule";
        edit.setAttribute("aria-label", "Edit " + rule.name);
        row.append(edit);
      }
      const remove = element("button", "Delete");
      remove.type = "button";
      remove.className = "secondary";
      remove.setAttribute("aria-label", "Delete " + rule.name);
      remove.onclick = async () => {
        if (!window.confirm("Delete the split rule for " + rule.destination + "?")) return;
        remove.disabled = true;
        try {
          await api("/rules/" + encodeURIComponent(rule.id), "DELETE");
          afterSave("Rule deleted.", "/pages/split-rules.html");
        } catch (error) {
          remove.disabled = false;
          feedback(error.message, true);
        }
      };
      row.append(remove);
    }
    list.append(row);
  }
  if (!list.children.length) list.append(element("li", "No rules yet."));
}

export async function showSplitRules(state) {
  const filter = byId("rule-filter");
  filter.onchange = () => renderRules(state.rules.filter((rule) => !filter.value || rule.status === filter.value), true, state.kyc);
  filter.onchange();
  showRunNow(state);
  showExpectedDate(state.salary);
  await loadSplitHistory();
  const query = new URLSearchParams(location.search);
  const destinations = state.wallets.map((item) => ({ ...item, key: "wallet", group: "Wallets" }))
    .concat(state.beneficiaries.map((item) => ({ ...item, key: "beneficiary", group: "Beneficiaries" })));
  const rules = state.rules.filter((rule) => !rule.archived);
  const ruleFor = (item) => rules.find((rule) => rule[item.key + "Id"] === item.id);
  const specified = destinations.find((item) => query.get(item.key) === item.id);
  const editing = rules.find((rule) => rule.id === query.get("edit")) || (specified && ruleFor(specified));
  const selected = specified || (editing && destinations.find((item) => editing[item.key + "Id"] === item.id));
  const choices = destinations.filter((item) => item === selected || !ruleFor(item));
  const form = byId("rule-form");
  if (!choices.length && !editing) {
    form.hidden = true;
    byId("rule-empty").hidden = false;
    return;
  }
  const fields = form.elements;
  function showDestinations() {
    fields.destination.replaceChildren(element("option", "Choose a saved destination"));
    fields.destination.options[0].value = "";
    for (const item of choices.filter((candidate) => candidate.key === fields.destinationType.value)) {
      const option = element("option", item.name + " · " + item.category);
      option.value = item.key + ":" + item.id;
      fields.destination.append(option);
    }
  }
  fields.destinationType.value = selected?.key || choices[0]?.key || "";
  fields.destinationType.onchange = showDestinations;
  showDestinations();
  if (selected) fields.destination.value = selected.key + ":" + selected.id;
  if (editing && !selected) {
    const legacy = element("option", editing.destination);
    legacy.value = "previous";
    fields.destination.append(legacy);
    fields.destination.value = legacy.value;
  }
  fields.destination.disabled = Boolean(editing || specified);
  fields.destinationType.disabled = fields.destination.disabled;
  const title = byId("rule-form-title");
  if (editing) {
    title.textContent = "Edit split rule";
    fields.type.value = editing.type === "savings" ? "fixed" : editing.type;
    fields.value.value = editing.value;
    fields.priority.value = Math.min(editing.priority, 10);
    fields.name.value = editing.name;
    const detail = await api("/rules/" + encodeURIComponent(editing.id));
    showActivity("rule-activity", detail.activity, "ruleId", editing.id, "This rule has no recorded executions yet.");
    if (editing.status !== "draft") byId("save-rule-draft").textContent = "Save as paused";
  } else if (specified) {
    title.textContent = "Create a rule for " + specified.name;
    fields.name.value = specified.name;
  }
  const next = specified
    ? (specified.key === "wallet" ? "/pages/wallets.html?id=" : "/pages/beneficiaries.html?id=") + encodeURIComponent(specified.id)
    : "/pages/split-rules.html";
  const cancel = byId("cancel-rule");
  cancel.hidden = !editing && !specified;
  cancel.href = next;
  function updateValueLabel() {
    const percent = fields.type.value === "percent";
    byId("value-label").textContent = percent ? "Percentage of salary" : "Amount (NGN)";
    if (percent) fields.value.max = "100";
    else fields.value.removeAttribute("max");
  }
  fields.type.onchange = updateValueLabel;
  updateValueLabel();
  const findDestination = () => choices.find((item) => item.key + ":" + item.id === fields.destination.value);
  fields.destination.onchange = () => {
    const destination = findDestination();
    if (destination && !fields.name.value) fields.name.value = destination.name;
    showActivation();
  };
  fields.destinationType.onchange = () => { showDestinations(); showActivation(); };
  function showActivation() {
    const destination = findDestination();
    const message = !state.kyc ? "Complete verification before activating a financial rule."
      : state.salary.account?.status !== "active" ? "Set up your salary account before activating a rule."
      : destination?.key === "beneficiary" && state.salary.provider === "paystack" && !destination.payoutLinked
        ? "Confirm this Beneficiary’s bank account before activation."
        : editing && !destination ? "Create a rule for a saved destination to activate it." : "";
    byId("rule-activation-message").hidden = !message;
    byId("rule-activation-message").textContent = message;
    byId("activate-rule").hidden = Boolean(message);
  }
  showActivation();
  onForm("rule-form", async (data) => {
    const destination = findDestination();
    const active = data.action === "activate";
    const values = { name: data.name, type: data.type, value: data.value, priority: data.priority,
      active };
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
    } else {
      if (!destination) throw new Error("Choose a destination for the rule.");
      await api("/rules", "POST", { ...values, [destination.key + "Id"]: destination.id });
    }
    afterSave(active ? "Rule activated." : editing?.status === "active" ? "Rule paused." : "Rule saved.", next);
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
