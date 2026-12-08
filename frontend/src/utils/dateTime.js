/**
 * Shared UTC-to-local timestamp parsing and formatting utilities.
 * Backend stores and emits all timestamps in UTC ISO-8601 ('...Z').
 * This utility converts them to the viewer's local timezone consistently.
 */

export function parseUtcDate(value) {
  if (!value) return null;
  if (value instanceof Date) {
    return Number.isNaN(value.getTime()) ? null : value;
  }
  const raw = String(value).trim();
  if (!raw) return null;

  // Normalize ISO timestamps that omit 'Z' or numeric offset so JS never treats UTC as local time.
  const hasTz = /([Zz]|[+-]\d{2}:?\d{2})$/.test(raw);
  const normalized = hasTz ? raw : `${raw}Z`;
  const parsed = new Date(normalized);
  return Number.isNaN(parsed.getTime()) ? null : parsed;
}

export function getLocalTimezoneOffsetLabel(date = new Date()) {
  // getTimezoneOffset() returns (UTC - local) in minutes, e.g. -330 for UTC+05:30
  const offsetMinutes = -date.getTimezoneOffset();
  const sign = offsetMinutes >= 0 ? "+" : "-";
  const absMins = Math.abs(offsetMinutes);
  const hours = String(Math.floor(absMins / 60)).padStart(2, "0");
  const mins = String(absMins % 60).padStart(2, "0");
  return `UTC${sign}${hours}:${mins}`;
}

export function getTzOffsetMinutes() {
  return new Date().getTimezoneOffset();
}

export function formatLocalDateTime(value, fallback = "Unavailable") {
  const dt = parseUtcDate(value);
  if (!dt) return fallback;
  const formatted = dt.toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
  return `${formatted} (${getLocalTimezoneOffsetLabel(dt)})`;
}

export function formatLocalDate(value, fallback = "N/A") {
  const dt = parseUtcDate(value);
  if (!dt) return fallback;
  return dt.toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}
