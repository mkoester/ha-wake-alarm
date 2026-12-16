// Gentle Wake card: one clock's alarms, for daily use. Design: docs/design.md § Card.
// Served by the integration (static path + extra JS URL), so it needs no manual resource.
// Plain custom elements, no Lit and no build step. Data comes from gentle_wake.list, changes go
// through the integration's actions, so the card needs no entity ids.

import {
  WEEKDAYS,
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
} from "./gentle-wake-lib.js";

const DOMAIN = "gentle_wake";

const STYLE = `
  ha-card { padding: 16px; }
  .header { display: flex; justify-content: space-between; align-items: baseline; gap: 8px; flex-wrap: wrap; }
  .name { font-size: 1.3em; font-weight: 500; }
  .next, .sub { color: var(--secondary-text-color); font-size: 0.9em; }
  .running { margin: 12px 0; padding: 12px; border-radius: 12px; background: var(--warning-color, #ffa600);
    color: var(--text-primary-color, #fff); display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  .running .phase { flex: 1; font-weight: 500; }
  .alarm { display: grid; grid-template-columns: auto 1fr auto; gap: 4px 12px; align-items: center;
    padding: 12px 0; border-top: 1px solid var(--divider-color); }
  .alarm.off .time, .alarm.off .label { opacity: 0.5; }
  .time { font-size: 1.8em; font-family: inherit; background: none; border: none; color: var(--primary-text-color);
    padding: 0; width: 3.2em; }
  .time.ampm { width: 4.6em; }
  .time:focus { outline: none; border-bottom: 1px solid var(--primary-color); }
  .area { color: var(--secondary-text-color); font-weight: 400; }
  .settings { background: none; border: none; cursor: pointer; color: var(--secondary-text-color); padding: 0 4px; }
  .label { font: inherit; background: none; border: none; border-bottom: 1px solid transparent; padding: 0;
    color: var(--primary-text-color); width: 100%; }
  .label:focus { outline: none; border-bottom-color: var(--primary-color); }
  .days { grid-column: 1 / 3; display: flex; gap: 4px; flex-wrap: wrap; }
  .day { min-width: 2.4em; padding: 4px 6px; border-radius: 16px; border: 1px solid var(--divider-color);
    background: none; color: var(--secondary-text-color); font: inherit; font-size: 0.85em; cursor: pointer; }
  .day.on { background: var(--primary-color); border-color: var(--primary-color); color: var(--text-primary-color, #fff); }
  .actions { grid-column: 1 / 4; display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
  .actions .sub { flex: 1; }
  button.text { background: none; border: none; color: var(--primary-color); font: inherit; font-size: 0.9em;
    cursor: pointer; padding: 4px 6px; border-radius: 6px; }
  button.text.danger { color: var(--error-color, #db4437); }
  button.solid { background: var(--card-background-color, #fff); color: var(--primary-text-color); border: none;
    border-radius: 18px; padding: 8px 14px; font: inherit; font-weight: 500; cursor: pointer; }
  .add { width: 100%; margin-top: 8px; padding: 10px; border: 1px dashed var(--divider-color); border-radius: 12px;
    background: none; color: var(--primary-color); font: inherit; cursor: pointer; }
  .error { color: var(--error-color, #db4437); }
  details.quick { grid-column: 1 / 4; font-size: 0.9em; }
  details.quick summary { cursor: pointer; color: var(--secondary-text-color); }
  .quick-grid { display: grid; grid-template-columns: auto 1fr; gap: 6px 12px; align-items: center; padding: 8px 0 0; }
  .quick-grid select, .quick-grid input { font: inherit; color: var(--primary-text-color);
    background: var(--card-background-color); border: 1px solid var(--divider-color); border-radius: 6px; padding: 4px 6px; }
  .quick-grid input { width: 4em; }
`;

class GentleWakeCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._data = null;
    this._error = null;
    this._signature = null;
    this._open = new Set(); // alarms whose quick settings are open, kept across re-renders
  }

  static getConfigForm() {
    return {
      schema: [{ name: "entry", required: true, selector: { config_entry: { integration: DOMAIN } } }],
      computeLabel: (schema) => (schema.name === "entry" ? "Gentle Wake" : undefined),
    };
  }

  static async getStubConfig(hass) {
    try {
      const entries = await hass.callWS({ type: "config_entries/get", domain: DOMAIN });
      return { entry: entries[0]?.entry_id ?? "" };
    } catch {
      return { entry: "" };
    }
  }

  setConfig(config) {
    this._config = { ...config };
    this._data = null;
    this._signature = null;
    if (this._hass) this.hass = this._hass;
    else this._render();
  }

  set hass(hass) {
    this._hass = hass;
    // Reload when any of the integration's entities changes: alarms toggled, retimed, ringing.
    const signature = Object.keys(hass.entities || {})
      .filter((id) => hass.entities[id].platform === DOMAIN)
      .map((id) => `${id}=${hass.states[id]?.last_updated}`)
      .join("|");
    if (signature !== this._signature) {
      this._signature = signature;
      this._load();
    }
  }

  connectedCallback() {
    // Relative days ("today", "tomorrow") move on at midnight.
    this._timer = setInterval(() => this._render(), 60000);
  }

  disconnectedCallback() {
    clearInterval(this._timer);
  }

  getCardSize() {
    return 2 + 2 * (this._data?.alarms.length ?? 1);
  }

  get _t() {
    return texts(this._hass?.locale?.language || this._hass?.language);
  }

  async _call(service, data, withResponse = false) {
    try {
      const result = await this._hass.callService(DOMAIN, service, data, undefined, true, withResponse);
      this._error = null;
      return result?.response;
    } catch (err) {
      this._error = err?.message || String(err);
      this._render();
      return undefined;
    }
  }

  async _load() {
    if (!this._config?.entry || !this._hass) {
      this._render();
      return;
    }
    const response = await this._call("list", { clock: this._config.entry }, true);
    if (response) this._data = response;
    this._render();
  }

  async _act(service, data) {
    await this._call(service, data);
    await this._load();
  }

  _render() {
    // Re-rendering replaces the inputs: wait while one of them is being edited.
    const active = this.shadowRoot.activeElement;
    if (active && (active.tagName === "INPUT" || active.tagName === "SELECT")) {
      this._renderPending = true;
      return;
    }
    this._renderPending = false;
    const t = this._t;
    let body;
    if (!this._config?.entry) body = `<div class="sub">${esc(t.pick)}</div>`;
    else if (!this._data) body = this._error ? `<div class="error">${esc(this._error)}</div>` : "";
    else body = this._renderClock(t);
    this.shadowRoot.innerHTML = `<style>${STYLE}</style><ha-card>${body}</ha-card>`;
    this._bind();
  }

  get _amPm() {
    return useAmPm(this._hass?.locale);
  }

  _renderClock(t) {
    const { clock, alarms } = this._data;
    const tz = this._hass.config?.time_zone;
    const now = new Date();
    const amPm = this._amPm;
    const next = clock.next_ring ? `${t.next}: ${describeRing(clock.next_ring, now, tz, t, amPm)}` : t.none;
    const area = clock.area ? ` <span class="area">(${esc(clock.area)})</span>` : "";
    const running = clock.ringing
      ? `<div class="running">
           <span class="phase">${esc(t.phases[clock.phase] || clock.phase)}</span>
           <button class="solid" data-act="snooze">${esc(t.snooze)}</button>
           <button class="solid" data-act="stop">${esc(t.stop)}</button>
         </div>`
      : "";
    const rows = sortAlarms(alarms).map((a) => this._renderAlarm(a, t, now, tz, amPm)).join("");
    const error = this._error ? `<div class="error">${esc(this._error)}</div>` : "";
    return `
      <div class="header">
        <span class="name">${esc(clock.name)}${area}
          <button class="settings" data-act="settings" title="${esc(t.settings)}" aria-label="${esc(t.settings)}"><ha-icon icon="mdi:cog"></ha-icon></button>
        </span>
        <span class="next">${esc(next)}</span>
      </div>
      ${running}${error}${rows}
      <button class="add" data-act="add">+ ${esc(t.add)}</button>`;
  }

  _renderAlarm(a, t, now, tz, amPm) {
    const id = esc(a.alarm_id);
    const days = WEEKDAYS.map(
      (d, i) =>
        `<button class="day ${a.weekdays.includes(d) ? "on" : ""}" data-act="day" data-id="${id}" data-day="${d}">${esc(t.days[i])}</button>`,
    ).join("");
    let status = a.enabled && a.next_ring ? describeRing(a.next_ring, now, tz, t, amPm) : t.off;
    status = `${describeDays(a.weekdays, t)} · ${status}`;
    if (a.skip_count) status += ` · ${t.skipped(a.skip_count)}`;
    if (a.mode === "reminder") status = `${t.reminder} · ${status}`;
    const skip = a.skip_count
      ? `<button class="text" data-act="unskip" data-id="${id}">${esc(t.unskip)}</button>`
      : a.enabled
        ? `<button class="text" data-act="skip" data-id="${id}">${esc(t.skipNext)}</button>`
        : "";
    return `
      <div class="alarm ${a.enabled ? "" : "off"}">
        <input class="time ${amPm ? "ampm" : ""}" type="text" inputmode="text" autocomplete="off"
          value="${esc(formatTime(a.time, amPm))}" data-act="time" data-id="${id}" aria-label="${esc(t.clock)}">
        <input class="label" value="${esc(isAutoLabel(a.label, a.time) ? "" : a.label)}" placeholder="${esc(t.name)}"
          data-act="label" data-id="${id}" aria-label="${esc(t.name)}">
        <ha-switch data-act="enabled" data-id="${id}" ${a.enabled ? "checked" : ""}></ha-switch>
        <div class="days">${days}</div>
        <div class="actions">
          <span class="sub">${esc(status)}</span>
          ${skip}
          <button class="text danger" data-act="delete" data-id="${id}">${esc(t.remove)}</button>
        </div>
        ${this._renderQuick(a, t)}
      </div>`;
  }

  _renderQuick(a, t) {
    const { clock } = this._data;
    const id = esc(a.alarm_id);
    const rows = [];
    if (clock.has_player) {
      if (clock.sounds) {
        const options = [{ id: "random", title: t.random }, ...clock.sounds]
          .map((s) => `<option value="${esc(s.id)}" ${s.id === a.sound ? "selected" : ""}>${esc(s.title)}</option>`)
          .join("");
        // A sound chosen in the media browser is not in the list: show it as unset rather than as another.
        const unset = clock.sounds.some((s) => s.id === a.sound) || a.sound === "random" ? "" : "<option selected></option>";
        rows.push(`<label>${esc(t.sound)}</label><select data-act="sound" data-id="${id}">${unset}${options}</select>`);
      } else {
        rows.push(`<label>${esc(t.sound)}</label><span class="sub">${esc(t.noFolder)}</span>`);
      }
    }
    if (a.mode !== "reminder") {
      // The same limits as the update action.
      const lead = (key, label, max) =>
        `<label>${esc(label)}</label><input type="number" min="0" max="${max}" step="1" value="${esc(a[key] ?? "")}" data-act="lead" data-key="${key}" data-max="${max}" data-id="${id}">`;
      if (clock.has_light) rows.push(lead("light_lead_min", t.lightLead, 90));
      if (clock.has_player) rows.push(lead("sound_lead_min", t.soundLead, 60));
    }
    if (!rows.length) return "";
    return `<details class="quick" data-id="${id}" ${this._open.has(a.alarm_id) ? "open" : ""}>
        <summary>${esc(t.quick)}</summary><div class="quick-grid">${rows.join("")}</div></details>`;
  }

  _alarm(id) {
    return this._data?.alarms.find((a) => a.alarm_id === id);
  }

  _bind() {
    const root = this.shadowRoot;
    const clock = { clock: this._config?.entry };
    root.querySelectorAll("ha-switch").forEach((el) => {
      el.checked = el.hasAttribute("checked");
      el.addEventListener("change", () => this._act("update", { alarm_id: el.dataset.id, enabled: el.checked }));
    });
    root.querySelectorAll("details.quick").forEach((el) => {
      el.addEventListener("toggle", () => (el.open ? this._open.add(el.dataset.id) : this._open.delete(el.dataset.id)));
    });
    root.querySelectorAll("select").forEach((el) => {
      el.addEventListener("change", () => el.value && this._act("update", { alarm_id: el.dataset.id, sound: el.value }));
    });
    root.querySelectorAll("input").forEach((el) => {
      el.addEventListener("change", () => {
        const id = el.dataset.id;
        const a = this._alarm(id);
        if (el.dataset.act === "lead") {
          const minutes = Math.round(Number(el.value));
          if (el.value !== "" && minutes >= 0 && minutes <= Number(el.dataset.max)) this._act("update", { alarm_id: id, [el.dataset.key]: minutes });
          else el.value = a[el.dataset.key] ?? "";
          return;
        }
        if (el.dataset.act === "time") {
          const time = parseTime(el.value);
          if (time === null) {
            this._error = this._t.badTime(el.value);
            el.value = formatTime(a.time, this._amPm); // back to what is stored
            this._renderPending = true;
            return;
          }
          if (time !== a.time) this._act("update", { alarm_id: id, time });
        }
        if (el.dataset.act === "label") {
          // An emptied name goes back to the automatic one, the time.
          const label = el.value.trim() || hhmm(a.time);
          if (label !== a.label) this._act("update", { alarm_id: id, label });
        }
      });
      el.addEventListener("keydown", (ev) => ev.key === "Enter" && el.blur());
      el.addEventListener("blur", () => this._renderPending && setTimeout(() => this._render()));
    });
    root.querySelectorAll("button").forEach((el) => {
      el.addEventListener("click", () => {
        const id = el.dataset.id;
        const a = this._alarm(id);
        switch (el.dataset.act) {
          case "settings": {
            // The integration's page: the clock's ⚙ holds the defaults, each alarm's ⋮ → Reconfigure its own.
            const path = `/config/integrations/integration/${DOMAIN}`;
            window.history.pushState(null, "", path);
            window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
            return undefined;
          }
          case "add":
            return this._act("create", { ...clock, time: "07:00:00" });
          case "stop":
          case "snooze":
            return this._act(el.dataset.act, clock);
          case "day":
            return this._act("update", { alarm_id: id, weekdays: toggleDay(a.weekdays, el.dataset.day) });
          case "skip":
            return this._act("skip", { alarm_id: id, count: a.skip_count + 1 });
          case "unskip":
            return this._act("skip", { alarm_id: id, count: 0 });
          case "delete":
            // eslint-disable-next-line no-alert
            if (window.confirm(this._t.confirmRemove(isAutoLabel(a.label, a.time) ? formatTime(a.time, this._amPm) : a.label)))
              return this._act("delete", { alarm_id: id });
            return undefined;
          default:
            return undefined;
        }
      });
    });
  }
}

if (!customElements.get("gentle-wake-card")) {
  customElements.define("gentle-wake-card", GentleWakeCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "gentle-wake-card",
    name: "Gentle Wake",
    description: "One alarm clock's alarms: times, days, on/off, skip, stop and snooze.",
    documentationURL: "https://github.com/mkoester/ha-gentle-wake",
  });
}
