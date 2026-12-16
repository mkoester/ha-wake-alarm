// Run: node --test tests/js
import assert from "node:assert/strict";
import { test } from "node:test";

import {
  describeDays,
  describeRing,
  esc,
  formatTime,
  hhmm,
  isAutoLabel,
  parseTime,
  sortAlarms,
  texts,
  toggleDay,
  useAmPm,
} from "../../custom_components/gentle_wake/frontend/gentle-wake-lib.js";

const de = texts("de-DE");
const en = texts("en");
const TZ = "Europe/Berlin";

test("texts fall back to English", () => {
  assert.equal(texts("de-AT"), de);
  assert.equal(texts("fr"), en);
  assert.equal(texts(undefined), en);
});

test("toggleDay keeps calendar order", () => {
  assert.deepEqual(toggleDay(["fri", "mon"], "wed"), ["mon", "wed", "fri"]);
  assert.deepEqual(toggleDay(["mon", "wed"], "mon"), ["wed"]);
});

test("describeDays names the common sets", () => {
  assert.equal(describeDays([], de), "Einmalig");
  assert.equal(describeDays(["fri", "thu", "wed", "tue", "mon"], de), "Werktags");
  assert.equal(describeDays(["sun", "sat"], en), "Weekends");
  assert.equal(describeDays(["mon", "tue", "wed", "thu", "fri", "sat", "sun"], en), "Every day");
  assert.equal(describeDays(["wed", "mon"], de), "Mo, Mi");
});

test("hhmm drops the seconds", () => {
  assert.equal(hhmm("06:40:00"), "06:40");
  assert.equal(hhmm(undefined), "");
});

test("describeRing counts calendar days in Home Assistant's time zone", () => {
  const now = new Date("2026-12-14T21:00:00+01:00"); // Monday evening in Berlin
  assert.equal(describeRing("2026-12-14T23:30:00+01:00", now, TZ, de), "heute, 23:30");
  assert.equal(describeRing("2026-12-15T06:40:00+01:00", now, TZ, de), "morgen, 06:40");
  assert.equal(describeRing("2026-12-16T06:40:00+01:00", now, TZ, de), "übermorgen, 06:40");
  assert.equal(describeRing("2026-12-23T06:40:00+01:00", now, TZ, de), "Mittwoch, 23.12., 06:40");
  assert.equal(describeRing("2026-12-23T06:40:00+01:00", now, TZ, en), "Wednesday, 23 Dec, 06:40");
  // 00:30 Berlin is still the previous day in UTC: the day comes from the zone, not from UTC.
  assert.equal(describeRing("2026-12-15T00:30:00+01:00", now, TZ, de), "morgen, 00:30");
});

test("esc makes text safe in HTML and attributes", () => {
  assert.equal(esc(`<b a="1">'&`), "&lt;b a=&quot;1&quot;&gt;&#39;&amp;");
  assert.equal(esc(null), "");
});

test("useAmPm follows Home Assistant's time format setting", () => {
  assert.equal(useAmPm({ time_format: "24", language: "en-US" }), false);
  assert.equal(useAmPm({ time_format: "12", language: "de" }), true);
  assert.equal(useAmPm({ time_format: "language", language: "de" }), false);
  assert.equal(useAmPm({ time_format: "language", language: "en-US" }), true);
});

test("formatTime in 24 hours and with AM/PM", () => {
  assert.equal(formatTime("06:40:00", false), "06:40");
  assert.equal(formatTime("18:05:00", true), "6:05 PM");
  assert.equal(formatTime("00:15:00", true), "12:15 AM"); // midnight is 12 AM
  assert.equal(formatTime("12:00:00", true), "12:00 PM"); // noon is 12 PM
  assert.equal(formatTime(undefined, false), "");
});

test("parseTime takes what people type", () => {
  for (const [text, want] of [
    ["6:40", "06:40:00"], ["06.40", "06:40:00"], ["640", "06:40:00"], ["0640", "06:40:00"],
    ["18", "18:00:00"], ["23:59", "23:59:00"], ["6:40 pm", "18:40:00"], ["6:40p", "18:40:00"],
    ["12:05 a.m.", "00:05:00"], ["12 PM", "12:00:00"], [" 7:00 AM ", "07:00:00"],
  ]) assert.equal(parseTime(text), want, text);
  for (const text of ["", "24:00", "6:60", "13 pm", "0 am", "abc", "6:4", "6m"]) assert.equal(parseTime(text), null, text);
});

test("sortAlarms orders by time, then name", () => {
  const a = (alarm_id, time, label) => ({ alarm_id, time, label });
  const sorted = sortAlarms([a("1", "07:00:00", "Work"), a("2", "06:30:00", "Gym"), a("3", "07:00:00", "Bus")]);
  assert.deepEqual(sorted.map((x) => x.alarm_id), ["2", "3", "1"]);
});

test("isAutoLabel spots the time used as a name", () => {
  assert.equal(isAutoLabel("07:00", "07:00:00"), true);
  assert.equal(isAutoLabel("", "07:00:00"), true);
  assert.equal(isAutoLabel("Work", "07:00:00"), false);
});

test("describeRing shows AM/PM when asked", () => {
  const now = new Date("2026-12-14T21:00:00+01:00");
  assert.equal(describeRing("2026-12-15T18:40:00+01:00", now, "Europe/Berlin", texts("en"), true), "tomorrow, 6:40 PM");
});
