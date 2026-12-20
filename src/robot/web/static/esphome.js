"use strict";

(() => {
  const root = document.querySelector("[data-esphome-devices]");
  if (!root) return;

  const parseOptions = (attribute) => {
    try { return JSON.parse(root.dataset[attribute] || "{}"); }
    catch (_) { return {}; }
  };
  const numericOptions = parseOptions("esphomeNumericOptions");
  const binaryOptions = parseOptions("esphomeBinaryOptions");

  // Keep the existing batch form and controls; only derive the displayed unit
  // and available boolean labels from their current draft values.
  root.querySelectorAll("[data-esphome-entity]").forEach((row) => {
    const quantity = row.querySelector('select[name$="_quantity"]');
    const canonical = row.querySelector("[data-esphome-canonical-unit]");
    if (!quantity) return;
    const entityType = row.querySelector('input[name$="_entity_type"]')?.value;
    const update = () => {
      if (canonical) canonical.textContent = numericOptions[quantity.value] || "—";
      if (entityType !== "binary_sensor") return;
      ["true", "false"].forEach((state) => {
        const select = row.querySelector(`select[name$="_${state}"]`);
        if (!select) return;
        const previous = select.value;
        select.replaceChildren(new Option("Select value", ""));
        (binaryOptions[quantity.value] || []).forEach((value) => {
          select.add(new Option(value, value, false, value === previous));
        });
      });
    };
    quantity.addEventListener("change", update);
    update();
  });

  root.querySelectorAll(".esphome-entities").forEach((section) => {
    const selectAll = section.querySelector("[data-esphome-select-all]");
    selectAll?.addEventListener("change", () => {
      section.querySelectorAll("[data-esphome-select-mapping]").forEach((checkbox) => {
        checkbox.checked = selectAll.checked;
      });
    });
  });

  root.querySelectorAll("[data-esphome-configure-sensors]").forEach((button) => {
    button.addEventListener("click", () => {
      const section = button.closest("[data-esphome-device]")?.querySelector("[data-esphome-entities]");
      if (!section) return;
      section.open = true;
      section.querySelector("summary")?.focus();
      section.scrollIntoView({ block: "start", behavior: "smooth" });
    });
  });

  const search = root.querySelector("[data-esphome-search]");
  const empty = root.querySelector("[data-esphome-filter-empty]");
  let filter = "all";
  const applyFilter = () => {
    if (!search || !empty) return;
    const term = search.value.trim().toLowerCase();
    let visible = 0;
    root.querySelectorAll("[data-esphome-device]").forEach((device) => {
      const text = device.textContent.toLowerCase();
      const matchesFilter = filter === "all"
        || (filter === "connected" && device.dataset.esphomeConnection === "connected")
        || (filter === "disconnected" && device.dataset.esphomeConnection !== "connected")
        || (filter === "disabled" && device.dataset.esphomeEnabled === "false")
        || (filter === "attention" && device.dataset.esphomeAttention === "true");
      device.hidden = !(matchesFilter && (!term || text.includes(term)));
      if (!device.hidden) visible += 1;
    });
    empty.hidden = visible !== 0;
  };
  search?.addEventListener("input", applyFilter);
  root.querySelectorAll("[data-esphome-filter]").forEach((button) => {
    button.addEventListener("click", () => {
      filter = button.dataset.esphomeFilter;
      root.querySelectorAll("[data-esphome-filter]").forEach((item) => {
        item.setAttribute("aria-pressed", String(item === button));
      });
      applyFilter();
    });
  });

  // Header controls are interactive descendants of <summary>. Stop their
  // clicks from also toggling the configured-device disclosure.
  root.querySelectorAll(".esphome-heading-actions button").forEach((button) => {
    button.addEventListener("click", (event) => event.stopPropagation());
  });
  root.querySelectorAll("[data-esphome-remove]").forEach((button) => {
    button.addEventListener("click", (event) => {
      if (!window.confirm("Remove this device? Its credential is preserved.")) event.preventDefault();
    });
  });

  root.querySelectorAll("form").forEach((form) => {
    ["input", "change"].forEach((eventName) => form.addEventListener(eventName, () => {
      form.dataset.esphomeDirty = "true";
    }));
  });

  // Confirmation is performed before the native revoke POST. The hidden
  // field stays empty unless the user confirms; the route also fails closed.
  root.querySelectorAll("form[data-esphome-revoke-form]").forEach((form) => {
    form.addEventListener("submit", (event) => {
      if (!window.confirm("Revoke authorization for this measurement?")) {
        event.preventDefault();
        return;
      }
      const confirmation = form.elements.namedItem("confirm");
      if (confirmation) confirmation.value = "yes";
    });
  });

  const liveFeedback = root.querySelector("[data-esphome-live-status]");
  const pageSummary = document.querySelector("[data-esphome-summary]");
  const discoveryStatus = root.querySelector("[data-esphome-discovery-status]");
  let statusRequest = null;
  let stopped = false;
  const connectedFreshObservation = (device, mapping) => {
    const observation = mapping?.observation;
    return device.enabled === true && device.connection === "connected"
      && mapping?.authorization === "authorized"
      && observation?.authorization === "authorized"
      && observation.status === "available" && observation.available === true
      && observation.fresh === true
      && observation.value !== null && observation.value !== undefined
      && ["string", "number", "boolean"].includes(typeof observation.value)
      && (typeof observation.value !== "number" || Number.isFinite(observation.value));
  };
  const displayValue = (observation) => {
    const value = String(observation.value);
    return observation.unit ? `${value} ${observation.unit}` : value;
  };
  const authorizationLabel = (mapping) => {
    if (!mapping) return "Not configured";
    if (mapping.authorization === "authorized") return "Authorized";
    if (mapping.authorization === "pending_reconciliation") return "Authorization pending";
    return "Saved · Not authorized";
  };
  const mappingStatusText = (device, mapping) => {
    if (!mapping || mapping.authorization !== "authorized") {
      return "Mapping is not authorized; no physical observation is displayed.";
    }
    const observation = mapping.observation;
    if (!observation) return "Awaiting accepted observation.";
    if (!connectedFreshObservation(device, mapping)) {
      return `Observation ${observation.status || "unavailable"}.`;
    }
    const age = observation.age_seconds == null ? "" : ` · age ${Number(observation.age_seconds).toFixed(1)} s`;
    return `Observation: ${displayValue(observation)} · available${age}`;
  };
  const clearDeviceObservations = (device) => {
    if (!device) return;
    device.querySelectorAll("[data-esphome-measurement-observation]").forEach((node) => {
      node.textContent = "—";
    });
    device.querySelectorAll("[data-esphome-observation]").forEach((node) => {
      node.textContent = "Observation unavailable.";
      node.dataset.esphomeObservation = "unavailable";
    });
  };
  const validateStatus = (data) => {
    if (!data || typeof data !== "object" || typeof data.revision !== "string"
      || !Array.isArray(data.devices) || !data.summary || typeof data.summary !== "object"
      || !["configured", "connected", "candidates", "authorized"].every((key) => Number.isFinite(data.summary[key]))) {
      throw new Error("malformed");
    }
    for (const device of data.devices) {
      if (!device || typeof device.id !== "string" || typeof device.enabled !== "boolean"
        || typeof device.connection !== "string" || !Number.isFinite(device.inventory_count)
        || !Number.isFinite(device.authorized_count) || !Array.isArray(device.mappings)) {
        throw new Error("malformed");
      }
      for (const mapping of device.mappings) {
        if (!mapping || typeof mapping.id !== "string" || typeof mapping.authorization !== "string") {
          throw new Error("malformed");
        }
        const observation = mapping.observation;
        if (observation != null && (typeof observation !== "object" || Array.isArray(observation)
          || typeof observation.status !== "string" || typeof observation.available !== "boolean"
          || typeof observation.fresh !== "boolean" || typeof observation.authorization !== "string"
          || (observation.value != null && !["string", "number", "boolean"].includes(typeof observation.value))
          || (observation.unit != null && typeof observation.unit !== "string"))) {
          throw new Error("malformed");
        }
      }
    }
    return data;
  };
  const renderStatus = (data) => {
    if (pageSummary) {
      pageSummary.textContent = `Configured: ${data.summary.configured} · Connected: ${data.summary.connected} · Authorized entities: ${data.summary.authorized}`;
    }
    if (discoveryStatus && data.discovery) {
      const details = ["services_seen", "services_resolved", "candidates_registered", "resolution_failures", "rejected"]
        .filter((key) => data.discovery[key] != null)
        .map((key) => `${key.replaceAll("_", " ")} ${data.discovery[key]}`).join(" · ");
      discoveryStatus.textContent = `mDNS status: ${data.discovery.state}${data.discovery.error ? ` — ${String(data.discovery.error).replaceAll("_", " ")}` : ""}${details ? ` · ${details}` : ""}`;
    }

    const dirtyForms = root.querySelectorAll('form[data-esphome-dirty="true"]');
    const revision = root.querySelector('form input[name="revision"]')?.value;
    if (revision && revision !== data.revision && dirtyForms.length && liveFeedback) {
      liveFeedback.textContent = "Configuration changed elsewhere. Review this draft before applying it.";
    }

    root.querySelectorAll("[data-esphome-device][data-esphome-provider-id]").forEach((element) => {
      const status = data.devices.find((item) => item.id === element.dataset.esphomeProviderId);
      if (!status) {
        clearDeviceObservations(element);
        return;
      }
      element.dataset.esphomeConnection = status.connection;
      element.dataset.esphomeEnabled = String(status.enabled);
      const label = status.enabled ? status.connection : "disabled";
      const connection = element.querySelector("[data-esphome-connection]");
      if (connection) connection.textContent = label;
      const enabled = element.querySelector("[data-esphome-enabled]");
      if (enabled) enabled.textContent = status.enabled ? "Yes" : "No";
      const advancedConnection = element.querySelector("[data-esphome-advanced-connection]");
      if (advancedConnection) advancedConnection.textContent = status.connection;
      const inventory = element.querySelector("[data-esphome-advanced-inventory]");
      if (inventory) inventory.textContent = String(status.inventory_count ?? 0);
      const count = element.querySelector("[data-esphome-inventory]");
      if (count) count.textContent = `${status.mappings.length} measurement${status.mappings.length === 1 ? "" : "s"}`;
      const authorizedCount = element.querySelector("[data-esphome-authorized]");
      if (authorizedCount) authorizedCount.textContent = `${status.authorized_count ?? 0} authorized`;
      const toggle = element.querySelector("[data-esphome-toggle]");
      if (toggle) {
        toggle.value = status.enabled ? "device_disable" : "device_enable";
        toggle.setAttribute("aria-label", `${status.enabled ? "Disable" : "Enable"} device ${element.querySelector(".esphome-device-title")?.textContent || ""}`.trim());
        toggle.title = `${status.enabled ? "Disable" : "Enable"} device`;
      }

      const mappings = new Map(status.mappings.map((mapping) => [mapping.id, mapping]));
      element.querySelectorAll("[data-esphome-sensor]").forEach((row) => {
        const mapping = mappings.get(row.dataset.esphomeMappingId);
        const valueNode = row.querySelector("[data-esphome-measurement-observation]");
        if (valueNode) valueNode.textContent = connectedFreshObservation(status, mapping)
          ? displayValue(mapping.observation) : "—";
        const authorizationNode = row.querySelector("[data-esphome-measurement-authorization]");
        if (authorizationNode) authorizationNode.textContent = authorizationLabel(mapping);
      });

      element.querySelectorAll("[data-esphome-mapping-status]").forEach((node) => {
        const mapping = mappings.get(node.dataset.esphomeMappingStatus);
        node.dataset.esphomeObservation = mapping && connectedFreshObservation(status, mapping)
          ? "available" : (mapping?.observation?.status || "unavailable");
        node.textContent = mappingStatusText(status, mapping);
      });
      element.querySelectorAll("[data-esphome-mapping-authorization]").forEach((node) => {
        const mapping = mappings.get(node.dataset.esphomeMappingAuthorization);
        node.textContent = mapping ? `Authorization: ${mapping.authorization.replaceAll("_", " ")}.` : "Mapping no longer exists.";
      });
    });
    applyFilter();
  };
  const requestStatus = () => {
    if (statusRequest) return statusRequest;
    const url = root.dataset.esphomeStatusUrl;
    if (!url) return Promise.reject(new Error("unavailable"));
    statusRequest = fetch(url, {headers: {Accept: "application/json"}, credentials: "same-origin"})
      .then(async (response) => {
        if (response.status === 401 || response.status === 403) throw new Error("authentication");
        if (!response.ok) throw new Error("unavailable");
        let data;
        try { data = await response.json(); }
        catch (_) { throw new Error("malformed"); }
        renderStatus(validateStatus(data));
      })
      .finally(() => { statusRequest = null; });
    return statusRequest;
  };
  const refreshButtons = [...root.querySelectorAll("[data-esphome-refresh]")];
  refreshButtons.forEach((button) => button.addEventListener("click", async () => {
    const device = button.closest("[data-esphome-device]");
    const feedback = device?.querySelector("[data-esphome-refresh-feedback]");
    if (button.disabled) return;
    button.disabled = true;
    button.setAttribute("aria-busy", "true");
    if (feedback) feedback.textContent = "Refreshing…";
    try {
      await requestStatus();
      if (feedback) feedback.textContent = "Status refreshed.";
    } catch (error) {
      clearDeviceObservations(device);
      if (feedback) feedback.textContent = error.message === "authentication"
        ? "Session expired. Sign in again to refresh status."
        : error.message === "malformed"
          ? "Invalid status response. Displayed observations were cleared."
          : "Status refresh failed. Check the connection and retry.";
    } finally {
      button.disabled = false;
      button.removeAttribute("aria-busy");
    }
  }));

  const poll = async () => {
    if (stopped || document.hidden) return;
    try {
      await requestStatus();
      if (liveFeedback && !liveFeedback.textContent.includes("Configuration changed")) liveFeedback.textContent = "";
    } catch (error) {
      root.querySelectorAll("[data-esphome-device]").forEach(clearDeviceObservations);
      if (liveFeedback) liveFeedback.textContent = error.message === "authentication"
        ? "Session expired. Sign in again to refresh ESPHome status."
        : "Live status updates are unavailable; displayed observations were cleared.";
      if (error.message === "authentication") stopped = true;
    }
  };
  const timer = window.setInterval(poll, 5000);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) poll(); });
  window.addEventListener("pagehide", () => { stopped = true; window.clearInterval(timer); });
  poll();
})();
