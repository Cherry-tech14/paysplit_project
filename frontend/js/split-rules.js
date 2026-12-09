import { afterSave, api, byId, element, feedback, listRow, money, onForm } from "./api.js";

export function renderRules(rules, editable = false) {
  const list = byId("rule-list");
  for (const rule of rules) {
    const amount = rule.type === "percent" ? rule.value + "%" : money(rule.value);
    const row = listRow(rule.name, rule.destination + " · " + rule.type, amount);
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
  renderRules(state.rules, true);
  for (const beneficiary of state.beneficiaries) {
    const option = element("option");
    option.value = beneficiary.name;
    byId("destinations").append(option);
  }
  const form = byId("rule-form");
  form.elements.type.onchange = () => {
    const percent = form.elements.type.value === "percent";
    byId("value-label").textContent = percent ? "Percentage of salary" : "Amount (NGN)";
    if (percent) form.elements.value.max = "100";
    else form.elements.value.removeAttribute("max");
  };
  onForm("rule-form", async (data) => {
    await api("/rules", "POST", data);
    afterSave("Rule saved.");
  });
  byId("split-balance").textContent = "Available: " + money(state.balance);
  byId("split-form").elements.cycle.value = new Date().toISOString().slice(0, 7);
  onForm("split-form", async (data) => {
    const result = await api("/split", "POST", data);
    afterSave("Split completed. " + money(result.distributed) + " distributed.");
  });
}
