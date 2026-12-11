async function openWorkspace() {
  const { api, byId, element, feedback, listRow, loginRedirect, money, sessionKey, workspace } =
    await import("/js/api.js");
  const page = document.body.dataset.page;
  if (!page) {
    location.replace("/pages/dashboard.html");
    return;
  }
  if (!localStorage.getItem(sessionKey)) {
    loginRedirect();
    return;
  }
  feedback("Loading your account…");
  const state = await api("/me");
  feedback("");
  workspace(state);
  if (page === "beneficiaries") {
    const { showBeneficiaries } = await import("/js/beneficiaries.js");
    await showBeneficiaries(state);
  } else if (page === "split-rules") {
    const { showSplitRules } = await import("/js/split-rules.js");
    await showSplitRules(state);
  } else if (page === "transactions") {
    const { showTransactions } = await import("/js/transactions.js");
    await showTransactions(state);
  } else if (page === "notifications") {
    const { showNotifications } = await import("/js/notifications.js");
    await showNotifications(state);
  } else if (page === "wallets") {
    const { showWallets } = await import("/js/wallets.js");
    await showWallets(state);
  } else if (page === "settings") {
    const { showSettings } = await import("/js/settings.js");
    showSettings(state);
  } else if (page === "kyc") {
    const { showVerification } = await import("/js/kyc.js");
    showVerification(state.verification, state.regions.find((region) => region.code === state.profile.country), Boolean(state.profile.phone));
  } else if (page === "dashboard") {
    const { renderRules } = await import("/js/split-rules.js");
    const { renderTransactions } = await import("/js/transactions.js");
    const { showSalary } = await import("/js/salary.js");
    const summary = state.transactions.filter((t) => t.affectsSalaryAccount);
    const successful = state.transactions.filter((t) => t.type === "transfer" && t.status === "completed");
    byId("greeting").textContent = state.user.name + " · " + new Date().toLocaleDateString(undefined, { dateStyle: "long" });
    byId("balance").textContent = money(state.balance);
    const period = byId("dashboard-period");
    function showPeriod() {
      const now = new Date(Date.now() + 3600000);
      const months = period.value === "month" ? 0 : 5;
      const first = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() - months, 1)).toISOString().slice(0, 7);
      const includes = (row) => period.value === "all" || new Date(Date.parse(row.createdAt) + 3600000).toISOString().slice(0, 7) >= first;
      const total = (rows) => rows.filter(includes).reduce((sum, row) => sum + Math.abs(row.amountMinor), 0) / 100;
      byId("income").textContent = money(total(summary.filter((row) => row.type === "payin")));
      byId("distributed").textContent = money(total(successful));
      const simulated = total(state.transactions.filter((row) => row.status === "simulated"));
      byId("dashboard-allocation-note").textContent = simulated ? money(simulated) + " in simulated Beneficiary transfers" : "";
    }
    period.onchange = showPeriod;
    showPeriod();
    const activeRules = state.rules.filter((rule) => rule.active && !rule.archived);
    renderRules(activeRules.slice(0, 4), false, state.kyc);
    if (activeRules.length > 4) byId("manage-rules").textContent = "View all " + activeRules.length;
    const walletRows = state.wallets.map((item) => listRow(item.name, item.category, money(item.balance)));
    byId("wallet-summary").append(...(walletRows.length ? walletRows : [element("li", "Create a Wallet for your first goal.")]));
    byId("wallet-total").textContent = money(state.wallets.reduce((sum, item) => sum + item.balance, 0));
    renderTransactions(summary.slice(0, 5));
    drawChart(summary.filter((row) => row.type === "payin").concat(successful), element, money);
    showSalary(state);
  }
}

function drawChart(rows, element, money) {
  const now = new Date();
  const months = Array.from({ length: 6 }, (_, i) => {
    const date = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() - 5 + i, 1));
    return { key: date.toISOString().slice(0, 7), label: date.toLocaleString(undefined, { month: "short", timeZone: "UTC" }),
             payin: 0, split: 0 };
  });
  for (const row of rows) {
    const month = months.find((m) => m.key === row.createdAt.slice(0, 7));
    if (month) month[row.type === "payin" ? "payin" : "split"] += Math.abs(row.amountMinor);
  }
  const max = Math.max(...months.flatMap((m) => [m.payin, m.split]));
  document.getElementById("chart-empty").hidden = max > 0;
  document.getElementById("chart").hidden = max === 0;
  document.getElementById("chart-legend").hidden = max === 0;
  if (max === 0) return;
  for (const month of months) {
    const group = element("div");
    group.className = "chart-group";
    const bars = element("div");
    bars.className = "chart-bars";
    const caption = month.label + ": income " + money(month.payin / 100) + ", distributed " + money(month.split / 100);
    group.title = caption;
    group.setAttribute("role", "img");
    group.setAttribute("aria-label", caption);
    for (const value of [month.payin, month.split]) {
      const bar = element("span");
      bar.style.height = (100 * value / max) + "%";
      bars.append(bar);
    }
    group.append(bars, element("span", month.label));
    document.getElementById("chart").append(group);
  }
}

openWorkspace().catch((error) => {
  const notice = document.getElementById("feedback");
  if (notice) {
    notice.textContent = error.message;
    notice.className = "error";
  }
});
