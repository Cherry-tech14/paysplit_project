import { emptyState, icon, setupSteps } from "./ui.js";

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
  const splash = page === "dashboard" ? element("div") : null;
  if (splash) {
    splash.className = "startup-splash";
    splash.setAttribute("aria-hidden", "true");
    splash.append(icon("brand"));
    document.body.append(splash);
  }
  let state;
  try {
    state = await api("/me");
  } finally {
    splash?.remove();
  }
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
    const successful = state.transactions.filter((t) => t.type === "transfer" && ["completed", "simulated"].includes(t.status));
    const latestSplit = state.splitHistory.find((item) => item.salaryAmount > 0 && Number.isFinite(item.remaining));
    const latestAllocated = latestSplit
      ? (latestSplit.walletAllocated || 0) + (latestSplit.beneficiaryTransferred || 0) + (latestSplit.simulated || 0)
      : 0;
    const firstName = state.profile.firstName || state.user.name.trim().split(/\s+/)[0];
    const initials = [firstName, state.profile.lastName].filter(Boolean).map((name) => [...name][0]);
    const hour = Number(new Date().toLocaleString("en-US", { hour: "2-digit", hour12: false, timeZone: "Africa/Lagos" }));
    const salutation = hour < 12 ? "Good Morning" : hour < 17 ? "Good Afternoon" : "Good Evening";
    byId("greeting").textContent = firstName ? salutation + ", " + firstName + "!" : "Home";
    byId("home-initials").textContent = initials.join("").toUpperCase() || "P";
    const today = new Date();
    const date = byId("home-date");
    date.dateTime = today.toISOString();
    const day = Number(today.toLocaleDateString("en-US", { day: "numeric", timeZone: "Africa/Lagos" }));
    const ordinal = day % 100 >= 11 && day % 100 <= 13 ? "th" : ({ 1: "st", 2: "nd", 3: "rd" }[day % 10] || "th");
    const weekday = today.toLocaleDateString("en-US", { weekday: "long", timeZone: "Africa/Lagos" });
    const month = today.toLocaleDateString("en-US", { month: "long", timeZone: "Africa/Lagos" });
    const year = today.toLocaleDateString("en-US", { year: "numeric", timeZone: "Africa/Lagos" });
    date.textContent = weekday + ", " + month + " " + day + ordinal + ", " + year;
    const headlineMoney = (value) => money(value).replace(/\.00$/, "");
    const eye = byId("balance-eye");
    function showBalance(masked) {
      byId("balance").textContent = masked ? "••••••" : headlineMoney(state.balance);
      eye.setAttribute("aria-pressed", String(masked));
      eye.setAttribute("aria-label", masked ? "Show balance" : "Hide balance");
    }
    showBalance(false);
    eye.onclick = () => showBalance(eye.getAttribute("aria-pressed") === "false");
    const bank = state.salary.account?.bank;
    byId("home-bank").textContent = bank ? "Direct deposit via " + bank : "Set up your salary account";
    if (state.salary.account?.status === "active") {
      byId("balance-title").textContent = "Salary Account Balance";
      byId("home-summary-pages").firstElementChild.setAttribute("aria-label", "Show salary account balance");
      byId("home-bank").textContent = "••••" + state.salary.account.accountNumber.slice(-4) + " " + state.salary.account.accountName;
      byId("home-account-details").hidden = false;
    }
    connectSetup(state, byId, firstName);
    const period = byId("dashboard-period");
    function showPeriod() {
      const now = new Date(Date.now() + 3600000);
      const months = period.value === "month" ? 0 : 5;
      const first = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() - months, 1)).toISOString().slice(0, 7);
      const includes = (row) => period.value === "all" || new Date(Date.parse(row.createdAt) + 3600000).toISOString().slice(0, 7) >= first;
      const total = (rows) => rows.filter(includes).reduce((sum, row) => sum + Math.abs(row.amountMinor), 0) / 100;
      byId("income").textContent = headlineMoney(latestAllocated);
      byId("distributed").textContent = headlineMoney(state.wallets.reduce((sum, item) => sum + item.balance, 0));
      const simulated = latestSplit?.simulated || 0;
      byId("dashboard-allocation-note").textContent = simulated ? money(simulated) + " in simulated Beneficiary transfers" : "";
      const running = state.rules.filter((rule) => rule.active && !rule.archived).length;
      const percent = latestSplit?.salaryAmount ? Math.round(latestAllocated / latestSplit.salaryAmount * 100) : 0;
      byId("summary-split-note").textContent = running
        ? running + (running === 1 ? " rule running" : " rules running") + (percent ? " · " + percent + "% of salary" : "")
        : "No active rules yet";
      byId("summary-wallet-note").textContent = state.wallets.length
        ? state.wallets.length + (state.wallets.length === 1 ? " active wallet" : " active wallets") : "No wallets yet";
    }
    period.onchange = showPeriod;
    showPeriod();
    const activeRules = state.rules.filter((rule) => rule.active && !rule.archived);
    renderRules(activeRules.slice(0, 4), false, state.kyc);
    if (activeRules.length > 4) byId("manage-rules").textContent = "View all " + activeRules.length;
    const walletRows = state.wallets.map((item) => listRow(item.name, item.category, money(item.balance)));
    byId("wallet-summary").append(...(walletRows.length ? walletRows : [element("li", "Create a Wallet for your first goal.")]));
    const nextSplit = state.salary.nextExpectedSplitDate || state.salary.nextExpectedDate;
    byId("wallet-total").textContent = nextSplit
      ? new Date(nextSplit + "T12:00:00Z").toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric", timeZone: "UTC" })
      : "Not scheduled";
    byId("summary-next-note").textContent = nextSplit ? "Fund status: Awaiting salary" : "Fund status: Unavailable";
    const recent = state.transactions.filter((row) => ["payin", "transfer", "split"].includes(row.type)).slice(0, 5);
    renderTransactions(recent, "dashboard");
    const draw = () => drawChart(summary.filter((row) => row.type === "payin").concat(successful), element, headlineMoney);
    byId("chart-period").onchange = byId("chart-mode").onchange = draw;
    draw();
    showSalary(state);
    connectSummaryPages(byId);
    showSalaryPartition(state.splitHistory, byId, headlineMoney);
    await showNotificationPreview(state.unreadNotifications, api, byId, element);
  }
}

function connectSummaryPages(byId) {
  const summary = byId("home-summary");
  const buttons = [...byId("home-summary-pages").querySelectorAll("button")];
  const cardStart = (index) => summary.children[index].offsetLeft - summary.children[0].offsetLeft;
  buttons.forEach((button, index) => {
    button.onclick = () => summary.scrollTo({ left: cardStart(index) });
  });
  summary.addEventListener("scroll", () => {
    const step = cardStart(1);
    const current = step ? Math.min(buttons.length - 1, Math.round(summary.scrollLeft / step)) : 0;
    buttons.forEach((button, index) => button.setAttribute("aria-current", String(index === current)));
  }, { passive: true });
}

function showSalaryPartition(history, byId, money) {
  const receipt = history.find((item) => item.salaryAmount > 0 && Number.isFinite(item.remaining));
  const beneficiaryAmount = (receipt?.beneficiaryTransferred || 0) + (receipt?.simulated || 0);
  byId("partition-wallets").textContent = money(receipt?.walletAllocated || 0);
  byId("partition-beneficiaries").textContent = money(beneficiaryAmount);
  if (!receipt) {
    byId("home-partition-amount").textContent = money(0);
    return;
  }

  const percent = Math.max(0, Math.min(100, receipt.remaining / receipt.salaryAmount * 100));
  // The colored arcs use the same salary base and destinations as the figures below them.
  let position = 0;
  for (const [id, amount] of [["home-ring-wallet", receipt.walletAllocated], ["home-ring-beneficiary", beneficiaryAmount]]) {
    const width = Math.max(0, Math.min(100 - position, amount / receipt.salaryAmount * 100));
    const gap = position && width ? Math.min(2, width / 2) : 0;
    const arc = byId(id);
    arc.toggleAttribute("hidden", width === 0);
    arc.setAttribute("stroke-dasharray", (width - gap) + " 100");
    arc.setAttribute("stroke-dashoffset", -(position + gap));
    position += width;
  }
  byId("home-partition-amount").textContent = money(receipt.remaining);
  byId("home-partition-note").textContent = Math.round(percent * 10) / 10 + "% left from last split";
  const link = byId("home-partition-receipt");
  link.href = "/pages/transactions.html?split=" + encodeURIComponent(receipt.split.id);
  link.hidden = false;
}

async function showNotificationPreview(unread, api, byId, element) {
  if (unread) {
    byId("home-notifications").setAttribute("aria-label", "Notifications, " + unread + " unread");
    byId("home-unread").hidden = false;
  }
  const message = byId("home-notice-message");
  try {
    const notices = (await api("/notifications")).slice(0, 3);
    if (!notices.length) {
      message.textContent = "You’re all caught up.";
      return;
    }
    const pages = byId("home-notice-pages");
    const buttons = notices.map((notice, index) => {
      const button = element("button");
      button.type = "button";
      button.setAttribute("aria-label", notice.title);
      button.setAttribute("aria-controls", message.id);
      button.onclick = () => show(index);
      return button;
    });
    function show(index) {
      message.textContent = notices[index].message;
      buttons.forEach((button, position) => button.setAttribute("aria-current", String(position === index)));
    }
    pages.append(...buttons);
    pages.hidden = false;
    show(0);
  } catch {
    message.textContent = "Notifications are temporarily unavailable.";
  }
}

function drawChart(rows, element, money) {
  const chart = document.getElementById("chart");
  const destinations = document.getElementById("chart-mode").value === "destinations";
  const names = destinations ? ["Wallets", "Beneficiaries"] : ["Income", "Allocated"];
  const lagos = new Date(Date.now() + 3600000);
  const count = Number(document.getElementById("chart-period").value);
  const months = Array.from({ length: count }, (_, i) => {
    const date = new Date(Date.UTC(lagos.getUTCFullYear(), lagos.getUTCMonth() - count + 1 + i, 1));
    return { key: date.toISOString().slice(0, 7), label: date.toLocaleString("en-NG", { month: "short", timeZone: "UTC" }), values: [0, 0] };
  });
  for (const row of rows) {
    const key = new Date(Date.parse(row.createdAt) + 3600000).toISOString().slice(0, 7);
    const month = months.find((item) => item.key === key);
    if (!month || (destinations && row.type !== "transfer")) continue;
    const first = destinations ? Boolean(row.walletId) : row.type === "payin";
    month.values[first ? 0 : 1] += Math.abs(row.amountMinor);
  }
  const max = Math.max(...months.flatMap((month) => month.values));
  const empty = document.getElementById("chart-empty");
  const legend = document.getElementById("chart-legend");
  empty.hidden = max > 0;
  document.getElementById("chart-plot").hidden = legend.hidden = !max;
  const readout = document.getElementById("chart-readout");
  readout.textContent = "";
  document.getElementById("cashflow-basis").textContent = destinations ? "allocated in this period" : "received in this period";
  chart.replaceChildren();
  legend.replaceChildren(...names.map((name) => element("li", name)));
  document.getElementById("cashflow-total").textContent = money(months.reduce((total, month) =>
    total + (destinations ? month.values[0] + month.values[1] : month.values[0]), 0) / 100);
  if (!max) {
    empty.replaceChildren(emptyState("No activity in this period"));
    return;
  }
  const intervals = destinations ? 2 : 4;
  const magnitude = Math.max(1, 10 ** Math.floor(Math.log10(max / intervals)));
  const step = Math.ceil(max / intervals / magnitude) * magnitude;
  const ceiling = step * intervals;
  const tick = new Intl.NumberFormat("en-NG", { style: "currency", currency: "NGN", notation: "compact", maximumFractionDigits: 2 });
  const axis = document.getElementById("chart-axis");
  axis.replaceChildren(...Array.from({ length: 5 }, (_, index) => element("span", tick.format((ceiling - step * index) / 100))));
  chart.style.gridTemplateColumns = "repeat(" + count + ", minmax(0, 1fr))";
  chart.classList.toggle("diverging-chart", destinations);
  for (const month of months) {
    const group = element("button");
    group.type = "button";
    group.className = "chart-group";
    const bars = element("div");
    bars.className = "chart-bars";
    group.title = month.label + " · " + names.map((name, i) => name + " " + money(month.values[i] / 100)).join(" · ");
    group.setAttribute("aria-pressed", "false");
    group.onclick = () => {
      for (const button of chart.children) button.setAttribute("aria-pressed", String(button === group));
      readout.textContent = group.title;
    };
    group.setAttribute("aria-label", group.title);
    for (const value of month.values) {
      const bar = element("span");
      if (!value) bar.className = "zero-bar";
      bar.style.height = (100 * value / ceiling) + "%";
      bars.append(bar);
    }
    const label = element("span", month.label);
    label.append(element("small", month.key.slice(2, 4)));
    group.append(bars, label);
    chart.append(group);
  }
  chart.lastElementChild.click();
}

function connectSetup(state, byId, firstName) {
  const dialog = byId("setup-dialog");
  const readyAccount = state.salary.account?.status === "active";
  const hasRule = state.rules.some((rule) => rule.active && !rule.archived);
  const hasDestination = state.wallets.length || state.beneficiaries.length;
  const configured = Boolean(readyAccount && hasRule);
  const complete = state.kyc && configured;
  const prompt = byId("setup-prompt");
  prompt.hidden = complete;
  const description = !state.kyc ? "Verify your account to unlock splitting and get a dedicated account number."
    : !readyAccount ? "Set up your dedicated salary account." : "Configure your first active salary rule.";
  byId("setup-prompt-note").textContent = description;
  const close = () => dialog.close();
  dialog.querySelector(".sheet-close").onclick = byId("welcome-skip").onclick = close;
  dialog.onclose = () => {
    if (["#setup", "#welcome"].includes(location.hash)) history.replaceState(null, "", location.pathname + location.search);
  };
  function open(welcome) {
    const steps = [
      { title: "Sign up Account", description: "Create your PaySplit account.", done: true },
      { title: "Profile & Identity Verification", description: "Verify using a government-issued ID.", done: state.kyc, current: !state.kyc },
      { title: "Setup Checklist", description: "Add your salary source and set your first rule.", done: configured, current: state.kyc && !configured }
    ];
    setupSteps(byId("setup-steps"), welcome ? steps.slice(1) : steps);
    byId("welcome-mark").hidden = byId("welcome-skip").hidden = !welcome;
    const progress = byId("setup-progress");
    progress.hidden = welcome;
    const percent = Math.round(steps.filter((step) => step.done).length / steps.length * 100);
    progress.textContent = percent + "%";
    progress.style.setProperty("--progress", percent + "%");
    byId("setup-title").textContent = welcome ? "Welcome to PaySplit" + (firstName ? ", " + firstName : "") + "!" : "Complete Account Setup";
    byId("setup-description").textContent = welcome ? "Your account is ready. Set up your profile and salary allocations." : complete ? "Your salary account and split rules are ready." : description;
    const next = byId("setup-next");
    next.textContent = !state.kyc ? "Continue to KYC" : !readyAccount ? "Set Up Salary Account" : !hasDestination ? "Create a Destination" : !hasRule ? "Set Up Split Rules" : "Go to Dashboard";
    next.href = !state.kyc ? "/pages/kyc.html" : !readyAccount ? "#salary-account" : !hasDestination ? "/pages/wallets.html" : !hasRule ? "/pages/split-rules.html" : "/pages/dashboard.html";
    next.onclick = close;
    if (!dialog.open) dialog.showModal();
  }
  prompt.onclick = () => open(false);
  function openFromHash() {
    if (["#setup", "#welcome"].includes(location.hash)) open(location.hash === "#welcome");
  }
  window.addEventListener("hashchange", openFromHash);
  openFromHash();
}

openWorkspace().catch((error) => {
  const notice = document.getElementById("feedback");
  if (notice) {
    notice.textContent = error.message;
    notice.className = "error";
  }
});
