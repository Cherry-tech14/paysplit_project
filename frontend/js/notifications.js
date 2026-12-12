import { afterSave, api, byId, element, feedback } from "./api.js";
import { emptyState, icon, selectSegment } from "./ui.js";

export async function showNotifications(state) {
  const list = byId("notification-list");
  const read = byId("read-notifications");
  const tabs = byId("notice-tabs");
  let notices;
  try {
    notices = await api("/notifications");
  } finally {
    list.setAttribute("aria-busy", "false");
  }
  const dateFormat = new Intl.DateTimeFormat("en-NG", { dateStyle: "long", timeZone: "Africa/Lagos" });
  const today = dateFormat.format(Date.now());
  const yesterday = dateFormat.format(Date.now() - 86400000);
  function show(filter) {
    selectSegment(tabs, filter);
    list.replaceChildren();
    let day;
    for (const notice of notices.filter((item) => filter === "all" || Boolean(item.readAt) === (filter === "read"))) {
      const date = dateFormat.format(new Date(notice.createdAt));
      if (day !== date) {
        day = date;
        list.append(element("h2", day === today ? "Today" : day === yesterday ? "Yesterday" : day));
      }
      const row = element("article");
      row.className = "notice-row";
      const mark = element("span");
      mark.className = "notice-icon";
      mark.append(icon(notice.splitId ? "rules" : "bell"));
      const copy = element("div");
      copy.append(element("strong", notice.title), element("p", notice.message));
      if (!notice.readAt) copy.append(element("small", "Unread"));
      if (notice.splitId) {
        const link = element("a", "View split");
        link.href = "/pages/transactions.html?split=" + encodeURIComponent(notice.splitId);
        copy.append(link);
      }
      row.append(mark, copy);
      list.append(row);
    }
    if (!list.children.length) list.append(emptyState(filter === "all" ? "No notifications yet" : "No " + filter + " notifications"));
  }
  tabs.onclick = (event) => {
    if (event.target.matches("button[value]")) show(event.target.value);
  };
  show("all");
  tabs.inert = false;
  read.hidden = !state.unreadNotifications && !notices.some((notice) => !notice.readAt);
  read.onclick = async () => {
    read.disabled = true;
    try {
      await api("/notifications/read", "POST");
      afterSave("Notifications marked as read.");
    } catch (error) {
      feedback(error.message, true);
    } finally {
      read.disabled = false;
    }
  };
}
