import { afterSave, api, byId, confirmReview, descriptionList, element, feedback, listRow, loginRedirect, money, onForm,
  operationReference, sessionKey, showFlash } from "./api.js";
import { salaryStatus } from "./salary.js";
import { renderTransactions, statusLabel } from "./transactions.js";

function showSignIn() {
  const token = new URLSearchParams(location.hash.slice(1)).get("reset");
  if (localStorage.getItem(sessionKey) && !token) {
    location.replace("/pages/admin.html");
    return;
  }
  showFlash();
  if (token) {
    history.replaceState(null, "", location.pathname);
    byId("admin-auth-title").textContent = "Reset admin password";
    byId("admin-sign-in").hidden = true;
    byId("admin-reset-confirm").hidden = false;
  }
  onForm("admin-reset-confirm", async (data) => {
    await api("/admin/password-reset/confirm", "POST", { ...data, token });
    localStorage.removeItem(sessionKey);
    afterSave("Password reset. Sign in with the new password.", "/pages/admin-login.html");
  });
  onForm("admin-sign-in", async (data) => {
    const result = await api("/admin/login", "POST", data);
    localStorage.setItem(sessionKey, result.token);
    location.replace("/pages/admin.html");
  });
  byId("show-reset").onclick = () => {
    const form = byId("admin-reset-request");
    form.hidden = !form.hidden;
    form.elements.email.value = byId("admin-sign-in").elements.email.value;
    if (!form.hidden) form.elements.email.focus();
  };
  onForm("admin-reset-request", async (data) => {
    await api("/admin/password-reset", "POST", data);
    feedback("If the address belongs to an administrator, look for the reset email.");
  });
}

function renderList(id, rows, empty) {
  byId(id).replaceChildren(...(rows.length ? rows : [element("li", empty)]));
}

async function showConsole() {
  if (!localStorage.getItem(sessionKey)) {
    loginRedirect();
    return;
  }
  const admin = await api("/admin/profile");
  byId("admin-identity").textContent = admin.name;
  byId("admin-email").textContent = admin.email;
  const adminFields = byId("admin-profile-form").elements;
  adminFields.firstName.value = admin.firstName || admin.name.split(" ")[0];
  adminFields.lastName.value = admin.lastName || admin.name.split(" ").slice(1).join(" ");
  adminFields.phone.value = admin.phone || "";
  showFlash();
  onForm("admin-profile-form", async (data) => {
    await api("/admin/profile", "PATCH", data);
    afterSave("Admin profile saved.");
  });
  byId("request-admin-password").onclick = async () => {
    try {
      await api("/admin/password-reset", "POST", { email: admin.email });
      feedback("Look for the password reset email.");
    } catch (error) {
      feedback(error.message, true);
    }
  };
  byId("admin-logout").onclick = async () => {
    try {
      await api("/logout", "POST");
      localStorage.removeItem(sessionKey);
      loginRedirect();
    } catch (error) {
      feedback(error.message, true);
    }
  };

  let page = 1;
  let search = "";
  let selected = null;
  let memberDetails = null;
  let requestNumber = 0;
  async function loadUser(id, focus = true) {
    selected = id;
    memberDetails = null;
    byId("admin-salary-form").hidden = true;
    const current = ++requestNumber;
    const result = await api("/admin/users/" + encodeURIComponent(id));
    if (current !== requestNumber) return;
    memberDetails = result;
    const { user, profile, verification, salary, wallets, beneficiaries, rules, transactions } = result;
    byId("admin-user").hidden = false;
    byId("admin-user-name").textContent = user.name;
    byId("admin-user-verification").textContent = verification.stage.replaceAll("_", " ");
    const fields = [["Email", user.email], ["Email confirmation", profile.emailVerified ? "Verified" : "Pending"],
      ["Country", profile.country], ["Phone", profile.phone], ["Salary balance", money(result.balances.balance)],
      ["Salary bank", salary.account?.bank], ["Salary account", salary.account?.accountNumber],
      ["Account name", salary.account?.accountName], ["Next expected salary", salary.nextExpectedDate]];
    byId("admin-user-summary").replaceChildren(...descriptionList(fields));
    byId("admin-salary-form").hidden = Boolean(result.payinIneligibleReason);
    byId("admin-payin-reason").textContent = result.payinIneligibleReason;
    const walletRule = (id) => rules.find((rule) => rule.walletId === id && !rule.archived)?.name;
    const beneficiaryRule = (id) => rules.find((rule) => rule.beneficiaryId === id && !rule.archived)?.name;
    renderList("admin-wallets", wallets.map((item) => listRow(item.name, [item.category, walletRule(item.id)].filter(Boolean).join(" · "),
      money(item.balance))), "No Wallets.");
    renderList("admin-beneficiaries", beneficiaries.map((item) => listRow(item.name,
      [item.category, item.bank, beneficiaryRule(item.id)].filter(Boolean).join(" · "), item.account)),
      "No beneficiaries.");
    renderList("admin-rules", rules.map((item) => listRow(item.name,
      [item.destination, item.category, "Priority " + item.priority, item.status].filter(Boolean).join(" · "),
      item.type === "percent" ? item.value + "%" : money(item.value))), "No rules.");
    renderList("admin-salaries", salary.payments.map(payrollRow), "No confirmed salary.");
    renderTransactions(transactions);
    if (focus) byId("admin-user-name").focus();
  }
  async function loadUsers() {
    const result = await api("/admin/users?" + new URLSearchParams({ page, search }));
    const rows = result.users.map((item) => {
      const row = listRow(item.name, [item.email, item.payinIneligibleReason].filter(Boolean).join(" · "),
        item.verification.replaceAll("_", " "));
      const view = element("button", "View");
      view.type = "button";
      view.className = "secondary";
      view.setAttribute("aria-label", "View " + item.name);
      view.onclick = () => loadUser(item.id).catch((error) => feedback(error.message, true));
      row.append(view);
      return row;
    });
    renderList("admin-user-list", rows, "No users match this search.");
    byId("admin-pagination").hidden = !result.hasMore && page === 1;
    byId("admin-page").textContent = "Page " + page;
    byId("admin-previous").disabled = page === 1;
    byId("admin-next").disabled = !result.hasMore;
  }
  onForm("user-search", async (data) => {
    search = data.search;
    page = 1;
    await loadUsers();
  });
  function changePage(delta) {
    return async () => {
      page += delta;
      try {
        await loadUsers();
      } catch (error) {
        page -= delta;
        feedback(error.message, true);
      }
    };
  }
  byId("admin-previous").onclick = changePage(-1);
  byId("admin-next").onclick = changePage(1);
  onForm("admin-salary-form", async ({ amount }) => {
    const userId = selected;
    const member = memberDetails;
    if (!member || member.payinIneligibleReason) throw new Error("Choose an eligible member for the test pay-in.");
    const content = element("div");
    const details = element("dl");
    details.append(...descriptionList([
      ["Member", member.user.name], ["Demo salary account", member.salary.account.accountNumber], ["Amount", money(Number(amount))]
    ]));
    const rules = element("ul");
    rules.className = "rows";
    const active = member.rules.filter((rule) => rule.active);
    for (const rule of active) {
      rules.append(listRow(rule.name, rule.destination + " · Priority " + rule.priority,
        rule.type === "percent" ? rule.value + "%" : money(rule.value)));
    }
    if (!rules.children.length) rules.append(element("li", "There are no active rules. This payment will be queued."));
    content.append(details, rules);
    if (!await confirmReview("Review test salary pay-in", content, "Confirm test pay-in")) return;
    const key = "paysplit_test_salary_" + admin.id + "_" + userId;
    const reference = operationReference(key, Number(amount).toFixed(2));
    const payment = await api("/admin/salary-payins", "POST", { userId, amount, reference, confirmed: true });
    sessionStorage.removeItem(key);
    if (selected === userId) {
      byId("admin-salary-form").reset();
      await loadUser(userId, false);
      feedback("Test salary recorded. " + salaryStatus[payment.status] + ".");
    }
    await Promise.all([loadOverview(), loadPayments()]);
    await viewPayment(payment.id);
  });
  let paymentPage = 1;
  let paymentFilters = {};
  async function loadPayments(next = paymentPage) {
    const result = await api("/admin/salary-payins?" + new URLSearchParams({ ...paymentFilters, page: next }));
    paymentPage = next;
    renderList("platform-salary-list", result.payments.map(payrollRow),
      paymentFilters.runs ? "No admin test runs match these filters." : "No salary payments match these filters.");
    byId("salary-pagination").hidden = paymentPage === 1 && !result.hasMore;
    byId("salary-page").textContent = "Page " + paymentPage;
    byId("salary-previous").disabled = paymentPage === 1;
    byId("salary-next").disabled = !result.hasMore;
  }
  onForm("admin-salary-filters", async (data) => {
    paymentFilters = data;
    await loadPayments(1);
  });
  byId("salary-previous").onclick = () => loadPayments(paymentPage - 1).catch((error) => feedback(error.message, true));
  byId("salary-next").onclick = () => loadPayments(paymentPage + 1).catch((error) => feedback(error.message, true));
  await Promise.all([loadUsers(), loadOverview(), loadPayments()]);
}

async function loadOverview() {
  const values = await api("/admin/overview");
  byId("admin-overview").replaceChildren(...descriptionList([
    ["Registered users", values.registeredUsers], ["Verified users", values.verifiedUsers], ["Unverified users", values.unverifiedUsers],
    ["Confirmed provider salary", money(values.confirmedSalary)], ["Confirmed demo salary", money(values.confirmedTestSalary)]
  ]));
}

function payrollRow(item) {
  const row = listRow(item.memberName || money(item.amount),
    [item.reference, item.cycle, salaryStatus[item.status],
      item.provider === "demo" ? "Demo" : item.provider === "hepaid" ? "HePaid Test Mode" : "Paystack Test Mode", item.message]
      .filter(Boolean).join(" · "), item.memberName ? money(item.amount) : "");
  const view = element("button", "View");
  view.type = "button";
  view.className = "secondary";
  view.onclick = () => viewPayment(item.id).catch((error) => feedback(error.message, true));
  row.append(view);
  return row;
}

async function viewPayment(id) {
  const payment = await api("/admin/salary-payins/" + encodeURIComponent(id));
  const run = payment.adminRun;
  const execution = payment.execution;
  byId("admin-payment-fields").replaceChildren(...descriptionList([
    ["Member", payment.memberName], ["Environment",
      payment.provider === "demo" ? "Demo" : payment.provider === "hepaid" ? "HePaid Test Mode" : "Paystack Test Mode"],
    ["Payment reference", payment.reference], ["Confirmed amount", money(payment.amount)],
    ["Confirmed at", payment.confirmedAt], ["Split status", salaryStatus[payment.status]], ["Next step", payment.message],
    ["Admin run", run?.id], ["Administrator", run?.adminName], ["Submitted at", run?.submittedAt],
    ["Submitted amount", run ? money(run.submittedAmount) : null],
    ["Remaining salary", execution?.remaining === undefined ? null : money(execution.remaining)]
  ]));
  renderList("admin-payment-allocations", (execution?.allocations || []).map((item) => listRow(
    item.description + (item.priority ? " · Priority " + item.priority : ""),
    [item.destination, item.requestedAmount === null ? "" : money(item.requestedAmount) + " requested",
      item.availableAmount === null ? "" : money(item.availableAmount) + " available", statusLabel(item), item.outcome, item.payoutMessage]
      .filter(Boolean).join(" · "), money(-item.amount))), "There is no split outcome for this payment yet.");
  if (!byId("admin-payment-dialog").open) byId("admin-payment-dialog").showModal();
}

if (document.body.dataset.page === "admin-login") {
  showSignIn();
} else {
  showConsole().catch((error) => feedback(error.message, true));
}
