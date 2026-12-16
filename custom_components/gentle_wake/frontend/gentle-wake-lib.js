// Pure helpers for the Gentle Wake card: texts, weekdays and dates. No DOM, no Home Assistant,
// so `node --test` can test them (tests/js/).

export const WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"];

const TEXTS = {
  en: {
    days: ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
    longDays: ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
    once: "Once",
    daily: "Every day",
    weekdays: "Weekdays",
    weekend: "Weekends",
    today: "today",
    tomorrow: "tomorrow",
    dayAfter: "the day after tomorrow",
    next: "Next",
    none: "No alarm set",
    off: "Off",
    add: "Add alarm",
    stop: "Stop",
    snooze: "Snooze",
    skipNext: "Skip next",
    unskip: "Undo skip",
    skipped: (n) => (n === 1 ? "next one skipped" : `next ${n} skipped`),
    remove: "Delete",
    confirmRemove: (label) => `Delete the alarm "${label}"?`,
    pick: "Choose an alarm clock in the card's settings.",
    phases: { fade: "Waking up", alarm: "Ringing", snoozed: "Snoozed" },
    clock: "Alarm clock",
    name: "Name",
    badTime: (text) => `"${text}" is not a time.`,
    settings: "Defaults and per-alarm settings",
    quick: "Settings",
    sound: "Sound",
    random: "Random",
    noFolder: "Set a sound folder in the clock's settings to choose here.",
    lightLead: "Light starts (min before)",
    soundLead: "Sound starts (min before)",
    reminder: "Reminder",
    date: ["en-GB", { day: "numeric", month: "short" }],
  },
  de: {
    days: ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"],
    longDays: ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"],
    once: "Einmalig",
    daily: "Täglich",
    weekdays: "Werktags",
    weekend: "Am Wochenende",
    today: "heute",
    tomorrow: "morgen",
    dayAfter: "übermorgen",
    next: "Nächster",
    none: "Kein Wecker gestellt",
    off: "Aus",
    add: "Wecker hinzufügen",
    stop: "Wecker aus",
    snooze: "Schlummern",
    skipNext: "Nächsten überspringen",
    unskip: "Nicht überspringen",
    skipped: (n) => (n === 1 ? "nächster wird übersprungen" : `nächste ${n} werden übersprungen`),
    remove: "Löschen",
    confirmRemove: (label) => `Den Wecker „${label}“ löschen?`,
    pick: "Wähle in den Karteneinstellungen einen Wecker.",
    phases: { fade: "Weckt gerade", alarm: "Klingelt", snoozed: "Schlummert" },
    clock: "Wecker",
    name: "Name",
    badTime: (text) => `„${text}“ ist keine Uhrzeit.`,
    settings: "Vorgaben und Einstellungen je Wecker",
    quick: "Einstellungen",
    sound: "Klang",
    random: "Zufällig",
    noFolder: "Lege in den Einstellungen des Weckers einen Klangordner fest, um hier zu wählen.",
    lightLead: "Licht ab (Min. vorher)",
    soundLead: "Klang ab (Min. vorher)",
    reminder: "Erinnerung",
    date: ["de-DE", { day: "2-digit", month: "2-digit" }],
  },
};

/** The texts for a language tag ("de", "de-AT", "en-GB"); English for anything else. */
export function texts(language) {
  return TEXTS[(language || "en").split("-")[0]] || TEXTS.en;
}

/** `days` with `day` added or removed, in calendar order. */
export function toggleDay(days, day) {
  const set = new Set(days);
  if (set.has(day)) set.delete(day);
  else set.add(day);
  return WEEKDAYS.filter((d) => set.has(d));
}

/** A short description of a set of weekdays: "Once", "Weekdays", "Mon, Wed". */
export function describeDays(days, t) {
  const on = WEEKDAYS.filter((d) => days.includes(d));
  const key = on.join(",");
  if (on.length === 0) return t.once;
  if (on.length === 7) return t.daily;
  if (key === "mon,tue,wed,thu,fri") return t.weekdays;
  if (key === "sat,sun") return t.weekend;
  return on.map((d) => t.days[WEEKDAYS.indexOf(d)]).join(", ");
}

/** "06:40:00" → "06:40". */
export function hhmm(time) {
  return (time || "").slice(0, 5);
}

/**
 * Whether times show as 12-hour with AM/PM, by Home Assistant's own rule (frontend `useAmPm`): the
 * profile's time format "12" or "24", or else what the language (or the system) uses.
 */
export function useAmPm(locale) {
  const format = locale?.time_format;
  if (format === "12") return true;
  if (format === "24") return false;
  const language = format === "system" ? undefined : locale?.language;
  return !!new Intl.DateTimeFormat(language, { hour: "numeric" }).resolvedOptions().hour12;
}

/** "18:05:00" → "18:05", or "6:05 PM" with AM/PM. */
export function formatTime(time, amPm) {
  const parts = /^(\d{1,2}):(\d{2})/.exec(time || "");
  if (!parts) return "";
  const [h, m] = [Number(parts[1]), Number(parts[2])];
  const mm = String(m).padStart(2, "0");
  if (!amPm) return `${String(h).padStart(2, "0")}:${mm}`;
  return `${h % 12 || 12}:${mm} ${h < 12 ? "AM" : "PM"}`;
}

/**
 * What someone typed as a time → "HH:MM:00", or null if it is not one. Takes "6:40", "06.40", "640",
 * "0640", "6" and an AM/PM suffix ("6:40 pm", "6:40p", "6:40 a.m.").
 */
export function parseTime(text) {
  const m = String(text ?? "")
    .trim()
    .toLowerCase()
    .match(/^(\d{1,2})(?:[:.h]?(\d{2}))?(?:\s*(a|p)\.?\s*(?:m\.?)?)?$/);
  if (!m) return null;
  let h = Number(m[1]);
  const min = Number(m[2] ?? 0);
  if (m[3]) {
    if (h < 1 || h > 12) return null;
    h = (h % 12) + (m[3] === "p" ? 12 : 0);
  }
  if (h > 23 || min > 59) return null;
  return `${String(h).padStart(2, "0")}:${String(min).padStart(2, "0")}:00`;
}

/** Alarms by time of day, then name: a stable order that does not jump when one is switched. */
export function sortAlarms(alarms) {
  return [...alarms].sort(
    (a, b) => a.time.localeCompare(b.time) || a.label.localeCompare(b.label) || a.alarm_id.localeCompare(b.alarm_id),
  );
}

/** Whether a label is only the automatic one, the alarm's time ("07:00"): then the card shows none. */
export function isAutoLabel(label, time) {
  return !label || label === hhmm(time);
}

/** The calendar date of `date` in the time zone `tz`, as a day number for differences. */
function dayNumber(date, tz) {
  const parts = Object.fromEntries(
    new Intl.DateTimeFormat("en-US", { timeZone: tz, year: "numeric", month: "numeric", day: "numeric" })
      .formatToParts(date)
      .map((p) => [p.type, p.value]),
  );
  return Date.UTC(+parts.year, +parts.month - 1, +parts.day) / 86400000;
}

/**
 * When `iso` is, seen from `now`, in the time zone `tz` (Home Assistant's, not the browser's),
 * with the time as `formatTime` gives it:
 * "today, 06:40", "tomorrow, 06:40", "the day after tomorrow, 06:40", else "Wednesday, 23 Dec, 06:40".
 */
export function describeRing(iso, now, tz, t, amPm = false) {
  const when = new Date(iso);
  const wall = new Intl.DateTimeFormat("en-GB", { timeZone: tz, hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
  const time = formatTime(wall.format(when), amPm);
  const diff = dayNumber(when, tz) - dayNumber(now, tz);
  const relative = [t.today, t.tomorrow, t.dayAfter][diff];
  if (relative !== undefined) return `${relative}, ${time}`;
  const weekday = (new Date(dayNumber(when, tz) * 86400000).getUTCDay() + 6) % 7; // 0 = Monday
  const date = new Intl.DateTimeFormat(t.date[0], { ...t.date[1], timeZone: tz }).format(when);
  return `${t.longDays[weekday]}, ${date}, ${time}`;
}

/** Text that is safe inside HTML, attribute values included. */
export function esc(value) {
  return String(value ?? "").replace(
    /[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c],
  );
}
