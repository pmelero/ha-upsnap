/**
 * UpSnap card for Home Assistant.
 *
 * Shows the computers of the UpSnap integration with their power state.
 * Tap a row to turn the computer on or off, hold it (or right-click) to open
 * its details. The integration serves this file and loads it in the frontend,
 * so no manual resource is needed.
 *
 * The DOM is built with createElement/textContent only: entity names and states
 * are never parsed as HTML.
 */

const CARD_VERSION = "0.3.0";
const DOMAIN = "upsnap";
const HOLD_MS = 500;
const TRANSITION_STATES = ["turning_on", "turning_off", "restarting"];
const ENTITY_ID = /^switch\.[a-z0-9_]+$/;

const STRINGS = {
  en: {
    description: "Turn your UpSnap computers on and off.",
    empty: "No UpSnap computers found.",
    confirm_off: "Turn off {name}?",
    title: "Title",
    entities: "Computers (empty: all)",
    confirm: "Ask before turning off",
  },
  es: {
    description: "Enciende y apaga tus equipos de UpSnap.",
    empty: "No hay equipos de UpSnap.",
    confirm_off: "¿Apagar {name}?",
    title: "Título",
    entities: "Equipos (vacío: todos)",
    confirm: "Preguntar antes de apagar",
  },
  de: {
    description: "Schalte deine UpSnap-Computer ein und aus.",
    empty: "Keine UpSnap-Computer gefunden.",
    confirm_off: "{name} ausschalten?",
    title: "Titel",
    entities: "Computer (leer: alle)",
    confirm: "Vor dem Ausschalten fragen",
  },
};

function localize(hass, key) {
  const language = (hass && hass.language ? hass.language : "en").split("-")[0];
  const table = STRINGS[language] || STRINGS.en;
  return table[key] || STRINGS.en[key] || key;
}

const STYLES = `
  ha-card { overflow: hidden; }
  .header {
    padding: 12px 16px 0;
    font-size: 16px;
    font-weight: 500;
    color: var(--primary-text-color);
  }
  .rows { padding: 4px 0; }
  .row {
    display: grid;
    grid-template-columns: 36px 1fr;
    column-gap: 12px;
    align-items: center;
    padding: 8px 16px;
    cursor: pointer;
    user-select: none;
    -webkit-tap-highlight-color: transparent;
    outline: none;
  }
  .row:focus-visible { background: var(--secondary-background-color); }
  .row.unavailable { cursor: default; opacity: 0.6; }
  .icon {
    width: 36px;
    height: 36px;
    border-radius: 50%;
    display: flex;
    align-items: center;
    justify-content: center;
    --mdc-icon-size: 20px;
  }
  .icon.blink ha-state-icon { animation: upsnap-blink 1.2s ease infinite; }
  .name {
    font-size: 14px;
    font-weight: 500;
    line-height: 20px;
    color: var(--primary-text-color);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .state {
    font-size: 12px;
    line-height: 16px;
    color: var(--secondary-text-color);
  }
  .empty { padding: 16px; color: var(--secondary-text-color); }
  @keyframes upsnap-blink { 50% { opacity: 0.3; } }
`;

function validateConfig(config) {
  if (!config || typeof config !== "object" || Array.isArray(config)) {
    throw new Error("Invalid configuration");
  }
  if (config.title !== undefined && typeof config.title !== "string") {
    throw new Error("title must be text");
  }
  if (config.confirm_off !== undefined && typeof config.confirm_off !== "boolean") {
    throw new Error("confirm_off must be true or false");
  }
  if (config.entities !== undefined) {
    if (!Array.isArray(config.entities)) {
      throw new Error("entities must be a list");
    }
    for (const entity of config.entities) {
      if (typeof entity !== "string" || !ENTITY_ID.test(entity)) {
        throw new Error(`Invalid entity: ${String(entity)}`);
      }
    }
  }
}

/** Return the UpSnap power switches, in the configured order or by name. */
function upsnapSwitches(hass, configured) {
  if (configured && configured.length) {
    return configured.filter((entityId) => hass.states[entityId]);
  }
  const registry = hass.entities || {};
  return Object.keys(hass.states)
    .filter(
      (entityId) =>
        entityId.startsWith("switch.") &&
        registry[entityId] &&
        registry[entityId].platform === DOMAIN
    )
    .sort((a, b) => {
      const nameA = hass.states[a].attributes.friendly_name || a;
      const nameB = hass.states[b].attributes.friendly_name || b;
      return nameA.localeCompare(nameB);
    });
}

function powerState(stateObj) {
  if (!stateObj || stateObj.state === "unavailable" || stateObj.state === "unknown") {
    return "unavailable";
  }
  return stateObj.attributes.power_state || stateObj.state;
}

function colorFor(state) {
  if (state === "on") return "var(--green-color, #4caf50)";
  if (TRANSITION_STATES.includes(state)) return "var(--orange-color, #ff9800)";
  return "var(--disabled-color, #9e9e9e)";
}

class UpsnapCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._rows = new Map();
    this._entityIds = [];
  }

  static getConfigForm() {
    return {
      schema: [
        { name: "title", selector: { text: {} } },
        {
          name: "entities",
          selector: {
            entity: { multiple: true, filter: { integration: DOMAIN, domain: "switch" } },
          },
        },
        { name: "confirm_off", selector: { boolean: {} } },
      ],
      computeLabel: (schema) => {
        const hass = document.querySelector("home-assistant")?.hass;
        const keys = { title: "title", entities: "entities", confirm_off: "confirm" };
        return localize(hass, keys[schema.name] || schema.name);
      },
    };
  }

  static getStubConfig() {
    return { confirm_off: true };
  }

  setConfig(config) {
    validateConfig(config);
    this._config = { confirm_off: false, ...config };
    this._entityIds = [];
    this._build();
  }

  set hass(hass) {
    this._hass = hass;
    const entityIds = upsnapSwitches(hass, this._config && this._config.entities);
    if (entityIds.join() !== this._entityIds.join()) {
      this._entityIds = entityIds;
      this._buildRows();
    }
    this._update();
  }

  getCardSize() {
    return 1 + Math.max(this._entityIds.length, 1);
  }

  getGridOptions() {
    // A list, like the entities card: as wide as the section and as tall as its
    // rows (a fixed number of grid rows would leave a gap under every computer).
    return { columns: 12, min_columns: 6 };
  }

  _build() {
    const root = this.shadowRoot;
    root.replaceChildren();
    const style = document.createElement("style");
    style.textContent = STYLES;
    const card = document.createElement("ha-card");
    if (this._config.title) {
      const header = document.createElement("div");
      header.className = "header";
      header.textContent = this._config.title;
      card.append(header);
    }
    this._list = document.createElement("div");
    this._list.className = "rows";
    card.append(this._list);
    root.append(style, card);
    this._rows.clear();
    if (this._hass) {
      this.hass = this._hass;
    }
  }

  _buildRows() {
    if (!this._list) return;
    this._list.replaceChildren();
    this._rows.clear();
    if (!this._entityIds.length) {
      const empty = document.createElement("div");
      empty.className = "empty";
      empty.textContent = localize(this._hass, "empty");
      this._list.append(empty);
      return;
    }
    for (const entityId of this._entityIds) {
      const row = document.createElement("div");
      row.className = "row";
      row.tabIndex = 0;
      row.setAttribute("role", "button");

      const icon = document.createElement("div");
      icon.className = "icon";
      const stateIcon = document.createElement("ha-state-icon");
      icon.append(stateIcon);

      const text = document.createElement("div");
      const name = document.createElement("div");
      name.className = "name";
      const state = document.createElement("div");
      state.className = "state";
      text.append(name, state);

      row.append(icon, text);
      this._attachActions(row, entityId);
      this._list.append(row);
      this._rows.set(entityId, { row, icon, stateIcon, name, state });
    }
  }

  _update() {
    const hass = this._hass;
    if (!hass) return;
    for (const [entityId, parts] of this._rows) {
      const stateObj = hass.states[entityId];
      const state = powerState(stateObj);
      const color = colorFor(state);
      const name = (stateObj && stateObj.attributes.friendly_name) || entityId;
      let label = state;
      if (stateObj && state !== "unavailable" && stateObj.attributes.power_state && hass.formatEntityAttributeValue) {
        label = hass.formatEntityAttributeValue(stateObj, "power_state");
      } else if (stateObj && hass.formatEntityState) {
        label = hass.formatEntityState(stateObj);
      }

      parts.name.textContent = name;
      parts.state.textContent = label;
      parts.stateIcon.hass = hass;
      parts.stateIcon.stateObj = stateObj;
      parts.stateIcon.style.color = color;
      parts.icon.style.background = `color-mix(in srgb, ${color} 20%, transparent)`;
      parts.icon.classList.toggle("blink", TRANSITION_STATES.includes(state));
      parts.row.classList.toggle("unavailable", state === "unavailable");
      parts.row.setAttribute("aria-label", `${name}: ${label}`);
    }
  }

  _attachActions(row, entityId) {
    let timer = null;
    let held = false;
    const clear = () => {
      if (timer) {
        clearTimeout(timer);
        timer = null;
      }
    };
    row.addEventListener("pointerdown", (event) => {
      if (event.button !== 0) return;
      held = false;
      clear();
      timer = setTimeout(() => {
        held = true;
        timer = null;
        this._moreInfo(entityId);
      }, HOLD_MS);
    });
    row.addEventListener("pointerup", clear);
    row.addEventListener("pointerleave", clear);
    row.addEventListener("pointercancel", clear);
    row.addEventListener("click", () => {
      if (held) {
        held = false;
        return;
      }
      this._toggle(entityId);
    });
    row.addEventListener("contextmenu", (event) => {
      event.preventDefault();
      clear();
      held = true;
      this._moreInfo(entityId);
    });
    row.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        this._toggle(entityId);
      }
    });
  }

  _toggle(entityId) {
    const hass = this._hass;
    const stateObj = hass && hass.states[entityId];
    if (!stateObj || powerState(stateObj) === "unavailable") return;
    const turnOff = stateObj.state === "on";
    if (turnOff && this._config.confirm_off) {
      const name = stateObj.attributes.friendly_name || entityId;
      // eslint-disable-next-line no-alert
      if (!window.confirm(localize(hass, "confirm_off").replace("{name}", name))) return;
    }
    hass.callService("switch", turnOff ? "turn_off" : "turn_on", { entity_id: entityId });
  }

  _moreInfo(entityId) {
    this.dispatchEvent(
      new CustomEvent("hass-more-info", {
        bubbles: true,
        composed: true,
        detail: { entityId },
      })
    );
  }
}

function defineCard() {
  if (window.customElements.get("upsnap-card")) return;
  window.customElements.define("upsnap-card", UpsnapCard);
  window.customCards = window.customCards || [];
  if (!window.customCards.some((card) => card.type === "upsnap-card")) {
    window.customCards.push({
      type: "upsnap-card",
      name: "UpSnap",
      description: localize(document.querySelector("home-assistant")?.hass, "description"),
      preview: true,
      documentationURL: "https://github.com/pmelero/ha-upsnap#dashboard-card",
    });
  }
  // eslint-disable-next-line no-console
  console.info(`%c UPSNAP-CARD %c ${CARD_VERSION} `, "color: white; background: #4caf50", "");
}

/**
 * Define the card once the frontend has started.
 *
 * The integration loads this file next to the frontend's own bundle, and this
 * small file usually runs first. Newer frontends (seen with 2026.10) then replace
 * window.customElements with a scoped registry polyfill, which forgets anything
 * defined before: the dashboard would report "Custom element doesn't exist".
 * So wait until the frontend has defined <home-assistant> in the registry it
 * uses. Loaded later (for example as a dashboard resource), it defines at once.
 */
function whenFrontendReady(callback) {
  if (window.customElements.get("home-assistant")) {
    callback();
    return;
  }
  setTimeout(() => whenFrontendReady(callback), 50);
}

whenFrontendReady(defineCard);
