const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");

const assets = process.argv[2];
const events = (target) => {
  target.listeners = {};
  target.addEventListener = (name, callback) => (target.listeners[name] ||= []).push(callback);
  target.fire = async (name, event = {}) => {
    let result;
    for (const listener of target.listeners[name] || []) result = await listener(event);
    return result;
  };
  return target;
};

async function addDialogClickPath() {
  const field = {focused: false, focus() { this.focused = true; }};
  const cancel = events({});
  const trigger = events({focused: false, focus() { this.focused = true; }});
  const dialog = events({open: false, shown: 0, closed: 0,
    showModal() { this.open = true; this.shown += 1; },
    close() { this.open = false; this.closed += 1; void this.fire("close"); },
    querySelector(selector) { return selector.includes("display_name") ? field : cancel; }});
  const document = {querySelector: (selector) => selector === "[data-esphome-add]" ? trigger : null,
    getElementById: (id) => id === "esphome-add-dialog" ? dialog : null};
  vm.runInNewContext(fs.readFileSync(path.join(assets, "esphome-dialog.js"), "utf8"), {document});
  await trigger.fire("click");
  assert.equal(dialog.shown, 1);
  assert.equal(dialog.open, true);
  assert.equal(field.focused, true);
  await cancel.fire("click");
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(dialog.open, false);
  assert.equal(trigger.focused, true);
  // Escape uses the native dialog cancel/close behavior; this script does not
  // cancel the browser's cancel event.
  assert.equal(dialog.listeners.cancel, undefined);
}

async function refreshAndRevokePaths() {
  const refresh = events({disabled: false, attrs: {}, setAttribute(name, value) { this.attrs[name] = value; },
    removeAttribute(name) { delete this.attrs[name]; }, closest() { return device; }});
  const feedback = {textContent: ""};
  const value = {textContent: "—"};
  const authorization = {textContent: "Authorized"};
  const mappingRow = {dataset: {esphomeMappingId: "mapping-1"}, querySelector(selector) {
    return selector === "[data-esphome-measurement-observation]" ? value
      : selector === "[data-esphome-measurement-authorization]" ? authorization : null;
  }};
  const badge = {textContent: "connected"};
  const enabled = {textContent: "Yes"};
  const inventory = {textContent: "1 measurement"};
  const advancedInventory = {textContent: "1"};
  const authorizedCount = {textContent: "1 authorized"};
  const title = {textContent: "Kitchen"};
  const toggle = {value: "device_disable", title: "Disable device", setAttribute(name, value) { this[name] = value; }};
  const draftField = {value: "Unsubmitted mapping draft"};
  const draftForm = events({dataset: {esphomeDirty: "true"}});
  const technicalObs = {dataset: {}, textContent: ""};
  const technicalAuth = {dataset: {esphomeMappingAuthorization: "mapping-1"}, textContent: ""};
  const device = {dataset: {esphomeProviderId: "node"}, querySelector(selector) {
    return ({"[data-esphome-refresh-feedback]": feedback, "[data-esphome-connection]": badge,
      "[data-esphome-enabled]": enabled, "[data-esphome-advanced-connection]": badge,
      "[data-esphome-advanced-inventory]": advancedInventory, "[data-esphome-inventory]": inventory,
      "[data-esphome-authorized]": authorizedCount, "[data-esphome-toggle]": toggle,
      "[data-esphome-refresh-feedback]": feedback,
      ".esphome-device-title": title})[selector] || null;
  }, querySelectorAll(selector) {
    if (selector === 'form[data-esphome-dirty="true"]') return [draftForm];
    if (selector === "[data-esphome-sensor]") return [mappingRow];
    if (selector === "[data-esphome-mapping-status]") return [technicalObs];
    if (selector === "[data-esphome-mapping-authorization]") return [technicalAuth];
    return [];
  }};
  const revokeConfirm = {value: ""};
  const revokeForm = events({elements: {namedItem: (name) => name === "confirm" ? revokeConfirm : null}});
  const root = {dataset: {esphomeStatusUrl: "/configuration/esphome/status", esphomeNumericOptions: "{}", esphomeBinaryOptions: "{}"},
    querySelector(selector) {
      if (selector === "[data-esphome-refresh-feedback]") return feedback;
      if (selector === "[data-esphome-live-status]") return liveFeedback;
      if (selector === 'form input[name="revision"]') return {value: "revision-1"};
      return null;
    },
    querySelectorAll(selector) {
      if (selector === "[data-esphome-refresh]") return [refresh];
      if (selector === "form") return [draftForm];
      if (selector === 'form[data-esphome-dirty="true"]') return [draftForm];
      if (selector === ".esphome-heading-actions button") return [refresh];
      if (selector === 'form[data-esphome-revoke-form]') return [revokeForm];
      if (selector === '[data-esphome-device][data-esphome-provider-id]') return [device];
      if (selector === "[data-esphome-device]") return [device];
      return [];
    }};
  const liveFeedback = {textContent: ""};
  const summary = {textContent: ""};
  const document = {hidden: true, querySelector: (selector) => selector === "[data-esphome-devices]" ? root
      : selector === "[data-esphome-summary]" ? summary : null,
    addEventListener() {}};
  let response = {summary: {configured: 1, connected: 1, candidates: 0, authorized: 1}, revision: "revision-1",
    devices: [{id: "node", enabled: true, connection: "connected", inventory_count: 1, authorized_count: 1,
      mappings: [{id: "mapping-1", authorization: "authorized", observation: {value: 23, unit: "c", status: "available",
        available: true, fresh: true, authorization: "authorized"}}]}]};
  const requests = [];
  let releaseFirstRequest;
  let firstRequestPending = true;
  const window = {confirm: () => true, setInterval: () => 1, clearInterval() {}, addEventListener() {}};
  const context = {document, window, fetch: async (url, options) => {
    requests.push({url, options});
    if (firstRequestPending) {
      firstRequestPending = false;
      return new Promise((resolve) => { releaseFirstRequest = () => resolve({ok: true, status: 200, json: async () => response}); });
    }
    return {ok: true, status: 200, json: async () => response};
  }, setTimeout, clearTimeout, console};
  vm.runInNewContext(fs.readFileSync(path.join(assets, "esphome.js"), "utf8"), context);
  const pendingRefresh = refresh.fire("click", {stopPropagation() {}});
  await Promise.resolve();
  assert.equal(feedback.textContent, "Refreshing…");
  assert.equal(refresh.disabled, true);
  await refresh.fire("click", {stopPropagation() {}});
  assert.equal(requests.length, 1);
  releaseFirstRequest();
  await pendingRefresh;
  assert.equal(requests.length, 1);
  assert.equal(requests[0].url, "/configuration/esphome/status");
  assert.equal(requests[0].options.credentials, "same-origin");
  assert.equal(value.textContent, "23 c");
  assert.equal(feedback.textContent, "Status refreshed.");
  assert.equal(badge.textContent, "connected");
  assert.equal(draftField.value, "Unsubmitted mapping draft");

  response.devices[0].mappings[0] = {id: "mapping-1", authorization: "unauthorized", observation: {
    value: 999, unit: "c", status: "stale", available: false, fresh: false, authorization: "unauthorized"}};
  await refresh.fire("click", {stopPropagation() {}});
  assert.equal(requests.length, 2);
  assert.equal(value.textContent, "—");
  assert.equal(authorization.textContent, "Saved · Not authorized");

  context.fetch = async () => { throw new Error("offline"); };
  await refresh.fire("click", {stopPropagation() {}});
  assert.equal(value.textContent, "—");
  assert.match(feedback.textContent, /Status refresh failed/);

  let prevented = false;
  window.confirm = () => false;
  await revokeForm.fire("submit", {preventDefault() { prevented = true; }});
  assert.equal(prevented, true);
  assert.equal(revokeConfirm.value, "");
  window.confirm = () => true;
  await revokeForm.fire("submit", {preventDefault() {}});
  assert.equal(revokeConfirm.value, "yes");
}

addDialogClickPath().then(refreshAndRevokePaths).catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
