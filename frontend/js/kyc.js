import { api, byId, element, feedback, onForm } from "/js/api.js";

import { setupSteps } from "./ui.js";

function render(check, profileReady, region) {
  const demo = check.mode === "demo";
  const provider = check.mode === "didit" ? "Didit" : "Dojah";
  const states = {
    not_started: ["Verification required", demo ? "Simulate an identity check using local demo funds."
      : "Complete your NIN or BVN lookup and camera check with " + provider + " before running a split."],
    pending: ["In progress", "Finish the provider’s check, return here and refresh your status."],
    approved: ["Verified", "Your ID and camera checks passed. You can now run a split."],
    declined: ["Verification unsuccessful", "The provider declined the attempt or the session expired. Start a new check to try again."],
    incomplete: ["Verification incomplete", "The provider finished without confirming both checks. Check the workflow settings before trying again."],
    setup_required: ["Verification setup needed", check.message],
    demo_complete: ["Demo check complete", "You can run a split with local demo funds."]
  };
  const stages = {
    pending_review: ["Pending review", "The provider is reviewing your verification. Refresh status for the result."],
    action_required: ["Action required", check.message || "Open the provider's verification session for the next step."],
    reverification_required: ["Re-verification required", "Start a new verification to restore access to financial actions."],
    rejected: ["Rejected", "The provider declined this attempt. Start again when you’re ready."],
  };
  const [title, description] = stages[check.stage] || states[check.status];
  byId("kyc-state").textContent = title;
  byId("kyc-description").textContent = description;
  if (!profileReady) byId("kyc-description").textContent = "Save your country and mobile number to start identity verification.";
  byId("complete-profile").hidden = profileReady;
  const approved = Boolean(check.kyc && profileReady);
  byId("verification-entry").hidden = approved;
  byId("verification-success").hidden = !approved;
  if (approved) {
    byId("approved-title").textContent = demo ? "Demo Check Complete" : "Identity Approved";
    byId("approved-description").textContent = demo ? "Your sample identity check is complete for demo funds."
      : region?.livenessRequired ? "Your identity and liveness checks have been authenticated by the provider." : "Your identity has been authenticated by the provider.";
    setupSteps(byId("approved-steps"), [
      { title: "Profile & Identity Verification", description: region?.livenessRequired ? "Biometric liveness" : "Identity check", current: true },
      { title: "Setup Checklist", description: "Income, Wallets & rules", current: true }
    ]);
  }
  const controls = byId(approved ? "approved-controls" : "verification-controls");
  controls.append(byId("kyc-checks"), byId("refresh-kyc"));
  byId("approved-evidence").hidden = demo;
  byId("kyc-checks").hidden = demo;
  const missing = ["declined", "incomplete"].includes(check.status) ? "No pass recorded" : "Awaiting verification";
  byId("id-result").textContent = check.identityPassed ? "Passed" : missing;
  byId("liveness-result").textContent = !region?.livenessRequired ? "Not required" : check.livenessPassed ? "Passed" : missing;
  byId("kyc-form").hidden = !profileReady || check.kyc || check.status === "setup_required" ||
    check.stage === "pending_review" || Boolean(check.url);
  byId("verify").textContent = demo ? "Complete demo verification" : check.status === "pending" ? "Resume verification" : "Start verification";
  const link = byId("hosted-check");
  const help = byId("hosted-help");
  link.hidden = !check.url;
  help.hidden = !check.url;
  if (check.url) link.href = check.url;
  else link.removeAttribute("href");
  byId("refresh-kyc").hidden = demo || check.status === "not_started";
  const methods = byId("kyc-form").elements.method;
  if (check.identityMethod) methods.value = check.identityMethod;
  methods.disabled = Boolean(check.identityMethod && check.status === "pending");
  methods.onchange();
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

export function showVerification(initial, region, phoneReady) {
  let current = initial;
  const profileReady = Boolean(region && phoneReady);
  const methods = byId("kyc-form").elements.method;
  for (const item of region?.methods || []) {
    const option = element("option", item.label);
    option.value = item.code;
    methods.append(option);
  }
  methods.onchange = () => {
    const label = methods.options[methods.selectedIndex]?.textContent;
    let description = "";
    if (methods.value) {
      description = current.mode === "demo" ? "Enter the sample 00000000000 for this demo."
        : "Enter your " + label + " and any required verification code on the provider’s secure form.";
      if (current.mode !== "demo" && region.livenessRequired) {
        description += " Have your camera ready and allow access when asked.";
      }
    }
    byId("identity-instructions").textContent = description;
    const sample = byId("kyc-form").elements.sampleIdentifier;
    const showSample = current.mode === "demo" && Boolean(methods.value);
    byId("demo-identifier").hidden = !showSample;
    byId("demo-identifier-label").textContent = "Sample " + (label || "identifier");
    sample.disabled = !showSample;
    sample.required = showSample;
  };
  render(current, profileReady, region);
  onForm("kyc-form", async ({ method, sampleIdentifier }) => {
    const path = current.mode === "demo" ? "/kyc/demo-verify" : "/kyc/start";
    current = await api(path, "POST", { method: method || current.identityMethod, sampleIdentifier });
    render(current, profileReady, region);
    if (current.kyc) byId("approved-title").focus();
    if (current.url) {
      const link = byId("hosted-check");
      link.focus();
      if (window.matchMedia("(max-width: 850px)").matches) location.assign(current.url);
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
      render(current, profileReady, region);
      feedback("Verification status updated.");
    } catch (error) {
      feedback(error.message, true);
    } finally {
      refresh.disabled = false;
    }
  };
}
