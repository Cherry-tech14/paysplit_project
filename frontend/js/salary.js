import { afterSave, api, byId, confirmReview, copyText, descriptionList, element, feedback, listRow, money, onForm } from "./api.js";

export const salaryStatus = {
  queued: "Confirmed, split queued", pending: "Payouts pending", completed: "Split completed",
  partial: "Partially completed", failed: "Split failed", additional_payment: "Held in salary account"
};

export function showExpectedDate(salary) {
  const format = (date) => new Date(date + "T12:00:00Z").toLocaleDateString("en-NG", { dateStyle: "long", timeZone: "UTC" });
  byId("expected-salary").textContent = salary.nextExpectedDate
    ? "Next expected salary " + format(salary.nextExpectedDate)
    : "Set the day you usually receive salary.";
  byId("expected-split").textContent = salary.nextExpectedSplitDate
    ? "Next expected split " + format(salary.nextExpectedSplitDate) + " after salary is confirmed."
    : "";
}

export function showRunNow(state) {
  const queued = state.salary.queued;
  byId("split-queued").textContent = queued
    ? money(queued.amount) + " confirmed for " + queued.cycle + ". " + (queued.message || "Ready for automatic splitting.")
    : state.salary.salaryAwaited ? "Salary is still awaited for this month." : "Waiting for an eligible confirmed salary payment.";
  if (!queued || !state.kyc) return;
  byId("run-salary-form").hidden = false;
  onForm("run-salary-form", async () => {
    const review = await api("/salary/review", "POST", { paymentId: queued.id });
    if (review.splitId) {
      afterSave("This salary already has a split.", "/pages/transactions.html?split=" + encodeURIComponent(review.splitId));
      return;
    }
    const content = element("div");
    const figures = element("dl");
    figures.append(...descriptionList([["Confirmed salary", money(review.salaryAmount)], ["Expected remainder", money(review.remaining)]]));
    const allocations = element("ul");
    allocations.className = "rows";
    for (const item of review.allocations) {
      allocations.append(listRow(item.name + " · Priority " + item.priority,
        [item.destination, money(item.requested) + " requested", item.reason, item.status === "pending" ? "Payout will need confirmation" : "",
          item.status === "simulated" ? "Simulated transfer" : ""].filter(Boolean).join(" · "), money(item.amount)));
    }
    content.append(figures, allocations);
    if (!await confirmReview("Review the salary split", content, "Confirm and run")) return;
    const result = await api("/salary/run", "POST", { paymentId: queued.id, review: review.review });
    afterSave(salaryStatus[result.status] + ".", "/pages/transactions.html?split=" + encodeURIComponent(result.splitId));
  });
}

export function setSalarySharing(account, copy, share) {
  const details = [account.accountName, account.bank, account.accountNumber].join("\n");
  copy.onclick = async () => {
    try {
      await copyText(details);
      feedback("Salary account details copied.");
    } catch (error) {
      feedback(error.message, true);
    }
  };
  if (share && navigator.share) {
    share.hidden = false;
    share.onclick = async () => {
      try {
        await navigator.share({ title: "PaySplit salary account", text: details });
      } catch (error) {
        if (error.name !== "AbortError") feedback(error.message, true);
      }
    };
  }
}

export function renderSplitHistory(list, items) {
  list.replaceChildren();
  for (const item of items) {
    const split = item.split;
    const figures = [
      item.salaryAmount !== undefined ? "Salary " + money(item.salaryAmount) : "",
      "Wallets " + money(item.walletAllocated), "Beneficiaries " + money(item.beneficiaryTransferred),
      item.pending ? "Pending " + money(item.pending) : "", item.simulated ? "Simulated " + money(item.simulated) : "",
      item.remaining !== undefined ? "Remaining " + money(item.remaining) : ""
    ];
    const row = listRow(new Date(split.createdAt).toLocaleDateString("en-NG") + " · " + (salaryStatus[split.status] || split.status),
      figures.filter(Boolean).join(" · "));
    const link = element("a", "View split");
    link.href = "/pages/transactions.html?split=" + encodeURIComponent(split.id);
    row.append(link);
    list.append(row);
  }
  if (!items.length) list.append(element("li", "No salary splits yet."));
}

export function showSalary(state) {
  const { account, provider, canProvision, payments } = state.salary;
  const status = byId("salary-account-status");
  const action = byId("salary-onboarding-link");
  if (account?.status === "active") {
    status.textContent = {
      demo: "Demo salary account. An administrator can record a test salary here.",
      paystack: "Dedicated NGN salary account in Paystack Test Mode.",
      hepaid: "Dedicated NGN salary account in HePaid Test Mode."
    }[account.provider];
    byId("salary-details").hidden = false;
    byId("salary-account-number").textContent = account.accountNumber;
    byId("salary-bank").textContent = account.bank;
    byId("salary-account-name").textContent = account.accountName;
    byId("salary-detail-actions").hidden = false;
    setSalarySharing(account, byId("copy-salary"), byId("share-salary"));
    const sync = byId("sync-salary");
    sync.hidden = account.provider !== "hepaid";
    sync.onclick = async () => {
      sync.disabled = true;
      sync.textContent = "Checking…";
      try {
        const result = await api("/salary/sync", "POST");
        if (result.recordedCount) {
          afterSave(result.recordedCount + (result.recordedCount === 1 ? " salary payment" : " salary payments") + " found.");
        } else {
          feedback("No new confirmed HePaid salary was found.");
        }
      } catch (error) {
        feedback(error.message, true);
      } finally {
        sync.disabled = false;
        sync.textContent = "Check for salary";
      }
    };
    if (!state.kyc) {
      action.textContent = "Resume verification to unlock financial actions";
      action.href = "/pages/kyc.html";
      action.hidden = false;
    }
  } else if (!state.profile.country || !state.profile.phone || !state.profile.firstName || !state.profile.lastName) {
    status.textContent = "Add your name, country and phone number to set up a salary account.";
    action.textContent = "Complete your profile";
    action.href = "/pages/settings.html#profile";
    action.hidden = false;
  } else if (!state.kyc) {
    status.textContent = "Complete the required verification checks to set up a salary account.";
    action.textContent = "Verify your identity";
    action.href = "/pages/kyc.html";
    action.hidden = false;
  } else if (canProvision) {
    status.textContent = account?.message || (account?.status === "provisioning"
      ? "The provider is provisioning your account. Check again for account details."
      : "Your salary account setup is queued. Check for account details.");
    const form = byId("provision-salary-form");
    form.hidden = false;
    form.querySelector("button").textContent = account ? "Check salary account" : "Request salary account";
    onForm("provision-salary-form", async () => {
      const result = await api("/salary/account", "POST");
      if (result.status === "active") afterSave("Your salary account is ready.");
      else feedback("Your salary account is being provisioned. Check again shortly.");
    });
  } else if (state.profile.country !== "NG") {
    status.textContent = "Salary collection is available for Nigerian profiles.";
  } else if (provider === "unconfigured") {
    status.textContent = "Salary accounts require a configured collection provider.";
  }
  showExpectedDate(state.salary);
  for (const payment of payments.slice(0, 3)) {
    const row = listRow(money(payment.amount), payment.cycle + " · " + salaryStatus[payment.status]);
    if (payment.splitId) {
      const link = element("a", "Receipt");
      link.href = "/pages/transactions.html?split=" + encodeURIComponent(payment.splitId);
      row.append(link);
    }
    byId("recent-salaries").append(row);
  }
  showRunNow(state);
}
