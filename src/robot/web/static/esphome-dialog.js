"use strict";

// Keep Add-device setup isolated from the rest of the ESPHome controller.
(() => {
  const trigger = document.querySelector("[data-esphome-add]");
  const dialog = document.getElementById("esphome-add-dialog");
  if (!trigger || !dialog || typeof dialog.showModal !== "function") return;

  trigger.addEventListener("click", () => {
    if (dialog.open) return;
    dialog.showModal();
    dialog.querySelector('[name="display_name"]')?.focus();
  });
  dialog.querySelector("[data-esphome-add-cancel]")?.addEventListener("click", () => dialog.close());
  dialog.addEventListener("close", () => trigger.focus());
})();
