# SPDX-License-Identifier: Apache-2.0
"""Physical observation adapter over the existing phos-hw controller service."""
from __future__ import annotations

from typing import Any

from robot.hardware.serial_controller import ControllerService
from robot.physical import (
    ObservationKind,
    ObservationSink,
    ObservationStatus,
    PhysicalConnection,
    PhysicalObservation,
    PhysicalProviderError,
    PhysicalProviderStatus,
    PhysicalSource,
    normalize_measurement,
)

# This is a mapping of existing accepted telemetry, not a new wire vocabulary.
NATIVE_MEASUREMENTS = {
    "temperature": ("temperature_c", "c"), "pressure": ("pressure_hpa", "hpa"),
    "humidity": ("humidity_percent", "%rh"),
    "aht21_temperature": ("aht21_temperature_c", "c"),
    "eco2": ("eco2_ppm", "ppm"), "tvoc": ("tvoc_ppb", "ppb"), "aqi": ("aqi_uba", "index"),
}


class NativeSerialPhysicalProvider:
    """No transport, reconnect loop or sensor state is duplicated here.

    The existing driver still owns sessions, heartbeat, validation and hot
    reconfiguration. Native LED output and touch retain their existing routes.
    """
    def __init__(self, controller: ControllerService, *, provider_id: str = "native-controller") -> None:
        self._controller = controller
        self._provider_id = provider_id

    @property
    def provider_id(self) -> str:
        return self._provider_id

    async def start(self, sink: ObservationSink) -> None:
        async def telemetry(kind: str, payload: dict, generation: int) -> None:
            source = "imu"
            values: dict[str, Any]
            if kind == "sensor_update":
                source = payload["sensor"]
                quantity, unit = NATIVE_MEASUREMENTS[source]
                observation_kind = ObservationKind.MEASUREMENT
                value, normalized_unit = normalize_measurement(quantity, payload["value"], unit)
                values = {"quantity": quantity, "value": value, "unit": normalized_unit}
            elif kind == "sensor_status":
                source = "air_quality"
                observation_kind = ObservationKind.AVAILABILITY
                values = {"validity": payload["validity"], "compensation_active": payload.get("compensation_active")}
            elif kind == "motion_update":
                observation_kind = ObservationKind.MOTION
                values = {"state": payload["state"], "intensity": payload["intensity"]}
            else:
                observation_kind = ObservationKind.ORIENTATION
                values = {name: tuple(payload[name][axis] for axis in ("x", "y", "z"))
                          for name in ("acceleration_m_s2", "angular_velocity_dps")}
            await sink(PhysicalObservation(self.provider_id, f"{self.provider_id}/{source}", generation,
                                           observation_kind, values, entity_id=source,
                                           status=ObservationStatus.UNKNOWN if observation_kind is ObservationKind.AVAILABILITY else ObservationStatus.AVAILABLE,
                                           provenance=("phos-hw-v1",)))

        self._controller.set_telemetry_sink(telemetry)
        await self._controller.start()

    async def stop(self) -> None:
        await self._controller.stop()

    def snapshot(self) -> PhysicalProviderStatus:
        status = self._controller.status()
        connection = PhysicalConnection(status["state"]) if self._controller.enabled else PhysicalConnection.DISABLED
        sources = tuple(PhysicalSource(f"{self.provider_id}/{name}", (metric,))
                        for name, (metric, _unit) in NATIVE_MEASUREMENTS.items())
        sources += (PhysicalSource(f"{self.provider_id}/imu", ("motion", "acceleration_m_s2", "angular_velocity_dps")),
                    PhysicalSource(f"{self.provider_id}/air_quality", ("availability",)))
        # Adapter-supported quantities are not proof that a controller has
        # advertised or produced every sensor. Domain services own freshness.
        capabilities = tuple(quantity for source in sources for quantity in source.quantities)
        error = PhysicalProviderError("connection_failed", retryable=True) if self._controller.connection_failed else None
        return PhysicalProviderStatus(self.provider_id, connection, connection is PhysicalConnection.CONNECTED,
                                      status["session_generation"], capabilities, sources, error)
