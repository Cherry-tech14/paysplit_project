import { api, byId, element, feedback, onForm } from "/js/api.js";

function render(check) {
  const demo = check.mode === "demo";
  const provider = check.mode === "didit" ? "Didit" : "Dojah";
  const states = {
    not_started: ["Verification required", demo ? "Simulate an identity check using local demo funds."
      : "Complete your NIN or BVN lookup and camera check with " + provider + " before running a split."],
    pending: ["Verification pending", "Finish the provider’s check, return here and refresh your status."],
    approved: ["Verified", "Your ID and camera checks passed. You can now run a split."],
    declined: ["Verification unsuccessful", "The provider declined the attempt or the session expired. Start a new check to try again."],
    incomplete: ["Verification incomplete", "The provider finished without confirming both checks. Check the workflow settings before trying again."],
    setup_required: ["Verification setup needed", check.message],
    demo_complete: ["Demo check complete", "You can run a split with local demo funds."]
  };
  const [title, description] = states[check.status];
  byId("kyc-state").textContent = title;
  byId("kyc-description").textContent = description;
  byId("kyc-checks").hidden = demo;
  const missing = ["declined", "incomplete"].includes(check.status) ? "No pass recorded" : "Awaiting verification";
  byId("id-result").textContent = check.identityPassed ? "Passed" : missing;
  byId("liveness-result").textContent = check.livenessPassed ? "Passed" : missing;
  byId("verification-link").textContent = check.kyc ? (demo ? "Demo check complete" : "Identity verified") : "Verify identity";
  byId("kyc-form").hidden = check.kyc || check.status === "setup_required" || Boolean(check.url);
  byId("verify").textContent = demo ? "Complete demo verification" : check.status === "pending" ? "Resume verification" : "Start verification";
  const link = byId("hosted-check");
  link.hidden = !check.url;
  if (check.url) link.href = check.url;
  else link.removeAttribute("href");
  byId("refresh-kyc").hidden = demo || check.status === "not_started";
}

async function openDojah(check) {
  if (!window.Connect) {
    await new Promise((resolve, reject) => {
      const script = element("script");
      script.src = "https://widget.dojah.io/widget.js";
      script.onload = resolve;
      script.onerror = () => reject(new Error("Could not load the Dojah identity check. Try again."));
      document.head.append(script);
    });
  }
  const { app_id, p_key, type, config, reference_id, metadata, user_data } = check;
  const widget = new window.Connect({
    app_id, p_key, type, config, reference_id, metadata, user_data,
    onSuccess: () => feedback("Check submitted. Refresh your status for the result.")
  });
  widget.setup();
  widget.open();
}

export function showVerification(initial) {
  let current = initial;
  render(current);
  onForm("kyc-form", async () => {
    const path = current.mode === "demo" ? "/kyc/demo-verify" : "/kyc/start";
    current = await api(path, "POST");
    render(current);
    if (current.url) {
      byId("hosted-check").focus();
    } else if (current.mode === "dojah" && current.reference_id) {
      await openDojah(current);
    }
  });
  const refresh = byId("refresh-kyc");
  refresh.onclick = async () => {
    refresh.disabled = true;
    feedback("Checking verification status…");
    try {
      current = await api("/kyc/refresh", "POST");
      render(current);
      feedback("Verification status updated.");
    } catch (error) {
      feedback(error.message, true);
    } finally {
      refresh.disabled = false;
    }
  };
}
