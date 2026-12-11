import { afterSave, api, byId, element, feedback, listRow, money, onForm } from "./api.js";

const ruleTypes = { fixed: "Fixed amount", percent: "Percentage", savings: "Savings" };

function accountLabel(beneficiary) {
  return beneficiary.bank + " ••••" + beneficiary.account.slice(-4);
}

export function renderRules(rules, beneficiaries, editable = false) {
  const list = byId("rule-list");
  for (const rule of rules) {
    const amount = rule.type === "percent" ? rule.value + "%" : money(rule.value);
    const beneficiary = beneficiaries.find((item) => item.id === rule.beneficiaryId);
    const destination = beneficiary?.name || rule.destination;
    const details = [
      destination !== rule.name ? "To " + destination : "",
      beneficiary ? accountLabel(beneficiary) : "",
      ruleTypes[rule.type]
    ].filter(Boolean).join(" · ");
    const row = listRow(rule.name, details, amount);
    if (editable) {
      const remove = element("button", "Remove");
      remove.className = "secondary";
      remove.setAttribute("aria-label", "Remove " + rule.name);
      remove.onclick = async () => {
        remove.disabled = true;
        try {
          await api("/rules/" + encodeURIComponent(rule.id), "DELETE");
          afterSave("Rule removed.");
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

export function showSplitRules(state) {
  renderRules(state.rules, state.beneficiaries, true);
  const form = byId("rule-form");
  const recipients = form.elements.beneficiaryId;
  for (const beneficiary of state.beneficiaries) {
    const option = element("option", beneficiary.name + " · " + accountLabel(beneficiary));
    option.value = beneficiary.id;
    recipients.append(option);
  }
  form.elements.type.onchange = () => {
    const kind = form.elements.type.value;
    const percent = kind === "percent";
    const savings = kind === "savings";
    byId("value-label").textContent = percent ? "Percentage of salary" : "Amount (NGN)";
    if (percent) form.elements.value.max = "100";
    else form.elements.value.removeAttribute("max");
    byId("rule-beneficiary-field").hidden = savings;
    byId("rule-add-beneficiary").hidden = savings || state.beneficiaries.length > 0;
    recipients.disabled = savings;
    form.elements.ruleLabel.placeholder = savings ? "Savings" : "Uses the beneficiary’s name";
  };
  form.elements.type.onchange();
  onForm("rule-form", async (data) => {
    await api("/rules", "POST", {
      name: data.ruleLabel, type: data.type, value: data.value, priority: data.priority,
      beneficiaryId: data.type === "savings" ? null : data.beneficiaryId
    });
    afterSave("Rule saved.");
  });
  byId("split-balance").textContent = "Available: " + money(state.balance);
  byId("split-form").elements.cycle.value = new Date().toISOString().slice(0, 7);
  onForm("split-form", async (data) => {
    const result = await api("/split", "POST", data);
    const message = {
      pending: "Split recorded. Paystack payouts are pending.",
      partial: "Split partially completed. Failed payouts returned to collection.",
      failed: "Payouts failed. Funds returned to collection."
    }[result.status];
    afterSave(message || "Split completed. " + money(result.distributed) + " distributed.");
  });
}
