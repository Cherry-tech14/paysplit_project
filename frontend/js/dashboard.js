async function openWorkspace() {
  const { afterSave, api, byId, element, feedback, loginRedirect, money, onForm, sessionKey, workspace } =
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
    showSplitRules(state);
  } else if (page === "transactions") {
    const { showTransactions } = await import("/js/transactions.js");
    showTransactions(state);
  } else if (page === "notifications") {
    const { showNotifications } = await import("/js/notifications.js");
    await showNotifications(state);
  } else if (page === "savings") {
    const { renderTransactions } = await import("/js/transactions.js");
    byId("savings-setup").hidden = state.hasSavingsWallet;
    byId("savings-balance").hidden = !state.hasSavingsWallet;
    byId("savings-allocations").hidden = !state.hasSavingsWallet;
    byId("savings-total").textContent = money(state.wallet.savings);
    renderTransactions(state.transactions.filter((t) => t.ruleType === "savings"), null, true);
    onForm("savings-form", async () => {
      await api("/wallets/savings", "POST");
      afterSave("Savings wallet created.");
    });
  } else if (page === "settings") {
    const { showSettings } = await import("/js/settings.js");
    showSettings(state);
  } else if (page === "kyc") {
    const { showVerification } = await import("/js/kyc.js");
    showVerification(state.verification);
  } else if (page === "dashboard") {
    const { renderRules } = await import("/js/split-rules.js");
    const { renderTransactions } = await import("/js/transactions.js");
    const summary = state.transactions.filter((t) => t.type !== "transfer");
    const total = (kind) => summary.filter((t) => t.type === kind).reduce((sum, t) => sum + Math.abs(t.amountMinor), 0);
    byId("greeting").textContent = state.user.name + " · " + new Date().toLocaleDateString(undefined, { dateStyle: "long" });
    byId("balance").textContent = money(state.balance);
    byId("income").textContent = money(total("payin") / 100);
    byId("distributed").textContent = money((total("split") - total("refund")) / 100);
    renderRules(state.rules.slice(0, 4), state.beneficiaries);
    if (state.rules.length > 4) byId("manage-rules").textContent = "View all " + state.rules.length;
    renderTransactions(summary.slice(0, 5));
    drawChart(summary, element, money);
    const checkout = state.features.payments === "paystack-test";
    renderUpcomingSplit(state.upcomingSplit, byId, money);
    byId("salary-option").hidden = !checkout;
    byId("funding-mode").textContent = checkout ? "Paystack test checkout" : "Simulated deposits use demo funds.";
    byId("fund-button").textContent = checkout ? "Open test checkout" : "Simulate pay-in";
    const pendingKey = "paysplit_checkout_" + state.user.id;
    let lastAmount, reference;
    onForm("payin-form", async (data) => {
      if (checkout) {
        const intent = await api("/payments/checkout", "POST", {
          amount: data.amount, autoSplit: data.autoSplit === "on"
        });
        sessionStorage.setItem(pendingKey, intent.reference);
        location.assign(intent.url);
      } else {
        if (data.amount !== lastAmount) {
          const bytes = crypto.getRandomValues(new Uint8Array(16));
          reference = Array.from(bytes, (n) => n.toString(16).padStart(2, "0")).join("");
          lastAmount = data.amount;
        }
        await api("/pay-in", "POST", { amount: data.amount, reference });
        afterSave("Pay-in recorded.");
      }
    });
    if (checkout) {
      const confirmForm = byId("confirm-form");
      const params = new URLSearchParams(location.search);
      const returnedReference = params.get("reference") || params.get("trxref");
      confirmForm.hidden = false;
      confirmForm.elements.reference.value = returnedReference || sessionStorage.getItem(pendingKey) || "";
      onForm("confirm-form", async (data) => {
        feedback("Checking your payment…");
        const result = await api("/payments/confirm", "POST", data);
        sessionStorage.removeItem(pendingKey);
        history.replaceState(null, "", location.pathname);
        const message = {
          completed: "Payment confirmed. The salary split for this cycle is recorded.",
          pending: "Payment confirmed. Salary split queued."
        }[result.salarySplit?.status];
        afterSave(message || "Payment confirmed.");
      });
      if (returnedReference) confirmForm.requestSubmit();
    }
  }
}

function renderUpcomingSplit(upcoming, byId, money) {
  if (!upcoming) return;
  const cycle = byId("upcoming-split-cycle");
  cycle.dateTime = upcoming.cycle;
  cycle.textContent = new Date(upcoming.cycle + "-01T00:00:00Z").toLocaleDateString(undefined, {
    month: "long", year: "numeric", timeZone: "UTC"
  });
  byId("upcoming-split-status").textContent = upcoming.status === "pending"
    ? money(upcoming.amount) + " salary confirmed. " + (upcoming.message || "Split queued.")
    : "Waiting for a confirmed salary payment.";
  byId("upcoming-split").hidden = false;
}

function drawChart(rows, element, money) {
  const now = new Date();
  const months = Array.from({ length: 6 }, (_, i) => {
    const date = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() - 5 + i, 1));
    return { key: date.toISOString().slice(0, 7), label: date.toLocaleString(undefined, { month: "short", timeZone: "UTC" }),
             payin: 0, split: 0 };
  });
  const splitDates = new Map(rows.filter((row) => row.type === "split").map((row) => [row.id, row.createdAt]));
  for (const row of rows) {
    const date = row.type === "refund" ? splitDates.get(row.splitId) || row.createdAt : row.createdAt;
    const month = months.find((m) => m.key === date.slice(0, 7));
    if (month && (row.type === "payin" || row.type === "split")) month[row.type] += Math.abs(row.amountMinor);
    if (month && row.type === "refund") month.split -= Math.abs(row.amountMinor);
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
