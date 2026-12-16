// Run: node --test tests/js
import assert from "node:assert/strict";
import { test } from "node:test";

import {
  describeDays,
  describeRing,
  esc,
  hhmm,
  texts,
  toggleDay,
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
