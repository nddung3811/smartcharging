export function notificationDeduplicationKey(notification) {
  const payload = notification?.payload || {};
  const entityKey = payload.entity_key;
  const entityId = payload.entity_id
    || (entityKey ? payload[entityKey] : null)
    || (entityKey ? payload.evidence?.[entityKey] : null)
    || payload.schedule_id
    || payload.session_id
    || payload.evidence?.schedule_id
    || payload.evidence?.session_id;
  if (!payload.event || !entityId) return `notification:${notification.id}`;
  return `${payload.event}:${entityId}`;
}

export function deduplicateNotifications(notifications) {
  const seen = new Set();
  return notifications.filter((notification) => {
    const key = notificationDeduplicationKey(notification);
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}
