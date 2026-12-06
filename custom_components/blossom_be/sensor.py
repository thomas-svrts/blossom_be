import logging
from datetime import datetime
from typing import Any
from .const import DOMAIN
from homeassistant.components.sensor import (
    RestoreSensor,
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.helpers.entity import Entity, DeviceInfo
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from .coordinator import BlossomDataUpdateCoordinator
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    ATTR_BATTERY_LEVEL,
    PERCENTAGE,
    UnitOfEnergy,
    UnitOfPower,
    UnitOfTemperature,
    UnitOfVolume,
    EntityCategory,
    UnitOfElectricCurrent,
)

_LOGGER = logging.getLogger(__name__)

class BlossomSensor(CoordinatorEntity, SensorEntity):
    """Representation of a standard Blossom sensor."""

    def __init__(
        self,
        coordinator: BlossomDataUpdateCoordinator,
        unique_id: str,
        device_id: str | None,
        parameter: str | None,
        device_class: SensorDeviceClass | None,
        state_class: SensorStateClass | None,
        unit_of_measurement: str | None,
        entity_category: str | None = None,
    ) -> None:
        super().__init__(coordinator)
        _LOGGER.debug("Init BlossomSensor: %s, parameter: %s", unique_id, parameter)
        self._attr_device_class = device_class
        self._attr_native_unit_of_measurement = unit_of_measurement
        if unit_of_measurement == UnitOfEnergy.WATT_HOUR:
            self._attr_suggested_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
            self._attr_suggested_display_precision = 0
        if unit_of_measurement == UnitOfEnergy.KILO_WATT_HOUR:
            self._attr_suggested_display_precision = 2
        self._attr_state_class = state_class
        self._attr_unique_id = unique_id
        self._attr_entity_category = entity_category
        self._parameter = parameter
        self._attr_translation_key = unique_id
        self._attr_has_entity_name = True
        
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, device_id)},
            manufacturer="Blossom",
        )
        
    @property
    def native_value(self) -> str | datetime | float | None:
        """Return the current state."""
        data = self.coordinator.data
        keys = self._parameter.split(".")
        previous_key = None

        for key in keys:
            if isinstance(data, dict):
                data = data.get(key)
            elif isinstance(data, list):
                key = int(key)
                data = data[key]
            else:
                if previous_key == "session" and data is None:
                    _LOGGER.debug("No session data; station status is '%s'.", 
                                  self.coordinator.data.get("home-charging-session", {}).get("status"))
                    if self._parameter == "home-charging-session.session.status":
                        return "not_active"
                _LOGGER.warning("Invalid key path: %s", self._parameter)
                return None
            previous_key = key
    
        if self._parameter == "home-charging-session.session.time_started_session" and data:
            return datetime.fromisoformat(data)
    
        if self._parameter == "home-charging-session.status" and isinstance(data, str):
            self._full_status = data
            parts = data.split("; info: ")
            if len(parts) >= 1:
                return parts[0].strip().lower()

        if self._parameter == "home-charging-session.session.status" and isinstance(data, str):
            return data.lower()
    
        return data
        
    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return extra state attributes."""
        attributes = {}
        if hasattr(self, "_full_status") and isinstance(self._full_status, str):
            parts = self._full_status.split("; info: ")
            if len(parts) > 1:
                attributes["status"] = parts[0].strip()
                attributes["info"] = parts[1].strip()
        return attributes


class BlossomEnergySensor(CoordinatorEntity, RestoreSensor):
    """Representation of a Blossom Energy sensor with state restoration for the Energy Dashboard."""

    def __init__(
        self,
        coordinator: BlossomDataUpdateCoordinator,
        unique_id: str,
        device_id: str | None,
        parameter: str | None,
        device_class: SensorDeviceClass,
        state_class: SensorStateClass,
        unit_of_measurement: str,
        entity_category: str | None = None,
        scale_factor: float = 1.0,
    ) -> None:
        super().__init__(coordinator)
        self._attr_device_class = device_class
        self._attr_native_unit_of_measurement = unit_of_measurement
        self._attr_state_class = state_class
        self._attr_unique_id = unique_id
        self._attr_entity_category = entity_category
        self._parameter = parameter
        self._attr_translation_key = unique_id
        self._attr_has_entity_name = True
        self._scale_factor = scale_factor
        self._last_known_value = 0.0

        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, device_id)},
            manufacturer="Blossom",
        )

    async def async_added_to_hass(self) -> None:
        """Run when entity about to be added to hass."""
        await super().async_added_to_hass()
        if (last_state := await self.async_get_last_state()) is not None:
            try:
                self._last_known_value = float(last_state.state)
            except (ValueError, TypeError):
                self._last_known_value = 0.0

    @property
    def native_value(self) -> float | None:
        """Return the current energy state, retaining last known value if session drops."""
        data = self.coordinator.data
        keys = self._parameter.split(".")

        for key in keys:
            if isinstance(data, dict):
                data = data.get(key)
            elif isinstance(data, list):
                data = data[int(key)]
            else:
                # If session drops or key path is missing, hold the last known value 
                # instead of resetting to 0, which breaks TOTAL_INCREASING statistics.
                return self._last_known_value

        if data is not None:
            try:
                val = float(data) * self._scale_factor
                self._last_known_value = val
                return val
            except (ValueError, TypeError):
                pass

        return self._last_known_value
      
        
async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities):   
    _LOGGER.debug("Setup_entry sensor platform.")
    coordinator = hass.data[DOMAIN][entry.entry_id]
    device_id = entry.entry_id
    
    entities = [
        BlossomSensor(coordinator, "peak_solar_capacity", device_id,    "hems.peak_solar_capacity",     SensorDeviceClass.POWER, None, UnitOfPower.WATT, EntityCategory.DIAGNOSTIC ),
        BlossomSensor(coordinator, "electricity_contract", device_id,   "hems.electricity_contract",    None, None, None, EntityCategory.DIAGNOSTIC ),
        BlossomSensor(coordinator, "user_setting_cap_value", device_id, "set_points.user_setting_cap_value",  SensorDeviceClass.POWER, None, UnitOfPower.WATT, EntityCategory.DIAGNOSTIC ),
        BlossomSensor(coordinator, "min_charge_rate", device_id,        "set_points.min_charge_rate",         SensorDeviceClass.POWER, None, UnitOfPower.WATT, EntityCategory.DIAGNOSTIC ),
        BlossomSensor(coordinator, "current_month_peak", device_id,     "set_points.current_month_peak",      SensorDeviceClass.POWER, SensorStateClass.MEASUREMENT, UnitOfPower.WATT, None ),   
        
        # Monthly Energy Consumption (Converted Wh to kWh for reliable Energy Dashboard tracking)
        BlossomEnergySensor(coordinator, "monthly_energy_consumption", device_id, "consumption.carConsumptionWh", SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING, UnitOfEnergy.KILO_WATT_HOUR, None, scale_factor=0.001),
        
        BlossomSensor(coordinator, "last_session_status", device_id,         "home-charging-session.session.status",    None, None, None, None ),   
        
        # Last Session Consumption (Protected with RestoreSensor and TOTAL_INCREASING)
        BlossomEnergySensor(coordinator, "last_session_consumption", device_id, "home-charging-session.session.kWh", SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING, UnitOfEnergy.KILO_WATT_HOUR, None ),   
        
        BlossomSensor(coordinator, "last_session_start", device_id,          "home-charging-session.session.time_started_session",    SensorDeviceClass.TIMESTAMP, None, None, None ),
        BlossomSensor(coordinator, "home_charging_status", device_id,   "home-charging-session.deviceStatus",    None, None, None, None ),
        
        BlossomSensor(coordinator, "energy_component_price", device_id,  "devices.0.device.charging_points.0.pricing_policy.energy_components.0.price",    SensorDeviceClass.MONETARY, None, "EUR/kWh", None ),   
    ]
    
    for ent in entities:
        _LOGGER.debug("Sensor entity: %s (translationkey: %s, has_entity_name: %s)", ent._attr_unique_id, ent._attr_translation_key, ent._attr_has_entity_name)
        
    async_add_entities(entities)
