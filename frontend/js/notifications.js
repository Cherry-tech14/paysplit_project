import { afterSave, api, byId, element, feedback } from "./api.js";

export async function showNotifications(state) {
  const list = byId("notification-list");
  const read = byId("read-notifications");
  list.replaceChildren(element("li", "Loading notifications…"));
  try {
    const notices = await api("/notifications");
    list.replaceChildren();
    for (const notice of notices) {
      const row = element("li");
      const details = element("span");
      const date = element("time", new Date(notice.createdAt).toLocaleString());
      date.dateTime = notice.createdAt;
      const time = element("small");
      time.append(date);
      if (!notice.readAt) time.append(" · Unread");
      details.append(element("strong", notice.title), element("small", notice.message), time);
      row.append(details);
      if (notice.splitId) {
        const link = element("a", "View split");
        link.href = "/pages/transactions.html?split=" + encodeURIComponent(notice.splitId);
        row.append(link);
      }
      list.append(row);
    }
    if (!notices.length) list.append(element("li", "No notifications yet."));
    read.hidden = !state.unreadNotifications && !notices.some((notice) => !notice.readAt);
  } catch (error) {
    list.replaceChildren();
    throw error;
  } finally {
    list.setAttribute("aria-busy", "false");
  }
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
