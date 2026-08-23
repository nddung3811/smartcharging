const TWO_DIGITS = new Intl.NumberFormat("vi-VN", { minimumIntegerDigits: 2, useGrouping: false });

export function formatClockMinute(value) {
  if (value === null || value === undefined || value === "") return null;
  const minute = Number(value);
  if (!Number.isFinite(minute)) return null;
  const normalized = ((Math.trunc(minute) % 1440) + 1440) % 1440;
  return `${TWO_DIGITS.format(Math.floor(normalized / 60))}:${TWO_DIGITS.format(normalized % 60)}`;
}

export function formatDurationMinutes(value) {
  if (value === null || value === undefined || value === "") return null;
  const minute = Number(value);
  if (!Number.isFinite(minute) || minute < 0) return null;
  const rounded = Math.round(minute);
  const hours = Math.floor(rounded / 60);
  const remainder = rounded % 60;
  if (!hours) return `${remainder} phút`;
  if (!remainder) return `${hours} giờ`;
  return `${hours} giờ ${remainder} phút`;
}

export function formatDatedMinute(value, baseDate) {
  if (value === null || value === undefined || value === "") return null;
  const minute = Number(value);
  if (!Number.isFinite(minute)) return null;
  const time = formatClockMinute(minute);
  if (!baseDate || !/^\d{4}-\d{2}-\d{2}$/.test(baseDate)) {
    const dayOffset = Math.floor(minute / 1440);
    return dayOffset > 0 ? `${time} · +${dayOffset} ngày` : time;
  }
  const [year, month, day] = baseDate.split("-").map(Number);
  const date = new Date(Date.UTC(year, month - 1, day + Math.floor(minute / 1440)));
  return `${time} · ${TWO_DIGITS.format(date.getUTCDate())}/${TWO_DIGITS.format(date.getUTCMonth() + 1)}/${date.getUTCFullYear()}`;
}
