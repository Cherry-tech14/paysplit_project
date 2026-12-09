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
    showBeneficiaries(state);
  } else if (page === "split-rules") {
    const { showSplitRules } = await import("/js/split-rules.js");
    showSplitRules(state);
  } else if (page === "transactions") {
    const { showTransactions } = await import("/js/transactions.js");
    showTransactions(state);
  } else if (page === "savings") {
    const { renderTransactions } = await import("/js/transactions.js");
    byId("savings-total").textContent = money(state.wallet.savings);
    renderTransactions(state.transactions.filter((t) => t.ruleType === "savings"), null, true);
  } else if (page === "settings") {
    byId("profile-name").textContent = state.user.name;
    byId("profile-email").textContent = state.user.email;
    byId("profile-id").textContent = state.user.id;
    byId("auth-mode").textContent = state.features.auth;
    byId("kyc-summary").textContent = state.kyc ? "Verification completed." : "Verification is required to run a split.";
    byId("sign-out").onclick = async () => {
      try {
        await api("/logout", "POST");
        localStorage.removeItem(sessionKey);
        location.replace("/");
      } catch (error) { feedback(error.message, true); }
    };
  } else if (page === "kyc") {
    const hosted = state.features.kyc === "dojah";
    byId("kyc-state").textContent = state.kyc ? "Verified" : "Verification required";
    byId("kyc-description").textContent = hosted
      ? "Complete the identity check with Dojah, then refresh your status."
      : "This local demo uses a simulated identity check. No identity documents are collected.";
    byId("kyc-form").hidden = state.kyc;
    byId("verify").textContent = hosted ? "Open identity check" : "Complete demo verification";
    byId("refresh-kyc").onclick = () => location.reload();
    onForm("kyc-form", async () => {
      if (!hosted) {
        await api("/kyc/demo-verify", "POST");
        afterSave("Demo identity check completed.");
        return;
      }
      const options = await api("/kyc/start", "POST");
      if (!window.Connect) {
        await new Promise((resolve, reject) => {
          const script = element("script");
          script.src = "https://widget.dojah.io/widget.js";
          script.onload = resolve;
          script.onerror = () => reject(new Error("Could not load the identity check."));
          document.head.append(script);
        });
      }
      const widget = new window.Connect({ ...options, onSuccess: () => feedback("Check submitted. Refresh to see your status.") });
      widget.setup();
    });
  } else if (page === "dashboard") {
    const { renderRules } = await import("/js/split-rules.js");
    const { renderTransactions } = await import("/js/transactions.js");
    const summary = state.transactions.filter((t) => t.type !== "transfer");
    const total = (kind) => summary.filter((t) => t.type === kind).reduce((sum, t) => sum + Math.abs(t.amount), 0);
    byId("greeting").textContent = state.user.name + " · " + new Date().toLocaleDateString(undefined, { dateStyle: "long" });
    byId("balance").textContent = money(state.balance);
    byId("income").textContent = money(total("payin"));
    byId("distributed").textContent = money(total("split"));
    renderRules(state.rules.slice(0, 4));
    if (state.rules.length > 4) byId("manage-rules").textContent = "View all " + state.rules.length;
    renderTransactions(summary.slice(0, 5));
    drawChart(summary, element, money);
    const checkout = state.features.payments === "paystack-test";
    byId("funding-mode").textContent = checkout ? "Paystack test checkout" : "Simulated deposits use demo funds.";
    byId("fund-button").textContent = checkout ? "Open test checkout" : "Simulate pay-in";
    const pendingKey = "paysplit_checkout_" + state.user.id;
    let lastAmount, reference;
    onForm("payin-form", async (data) => {
      if (checkout) {
        const intent = await api("/payments/checkout", "POST", data);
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
      byId("confirm-form").hidden = false;
      byId("confirm-form").elements.reference.value = new URLSearchParams(location.search).get("reference")
        || sessionStorage.getItem(pendingKey) || "";
      onForm("confirm-form", async (data) => {
        await api("/payments/confirm", "POST", data);
        sessionStorage.removeItem(pendingKey);
        history.replaceState(null, "", location.pathname);
        afterSave("Payment confirmed.");
      });
    }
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
    if (month && (row.type === "payin" || row.type === "split")) month[row.type] += Math.abs(row.amount);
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
    const caption = month.label + ": income " + money(month.payin) + ", distributed " + money(month.split);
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
