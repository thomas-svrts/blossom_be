import logging
from homeassistant.components.number import NumberDeviceClass, NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory, UnitOfPower
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from .coordinator import BlossomDataUpdateCoordinator
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

# The cap is the household peak, so the charger's min_charge_rate does not bound it.
MIN_BILLED_PEAK_W = 2500
FALLBACK_MAX_CAP_W = 11040
CAP_STEP_W = 100


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback):
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([BlossomPeakPowerNumber(coordinator, entry.entry_id)])


class BlossomPeakPowerNumber(CoordinatorEntity, NumberEntity):
    _attr_has_entity_name = True
    _attr_translation_key = "peak_power"
    _attr_mode = NumberMode.SLIDER
    _attr_device_class = NumberDeviceClass.POWER
    _attr_native_unit_of_measurement = UnitOfPower.WATT
    _attr_native_step = CAP_STEP_W
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:home-lightning-bolt-outline"

    def __init__(self, coordinator: BlossomDataUpdateCoordinator, device_id: str):
        super().__init__(coordinator)
        self.device_id = device_id
        self._attr_unique_id = "peak_power"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, device_id)},
            manufacturer="Blossom",
        )

    @property
    def _set_points(self) -> dict:
        data = self.coordinator.data or {}
        return data.get("set_points") or {}

    @property
    def native_value(self) -> float | None:
        return self._set_points.get("user_setting_cap_value")

    @property
    def native_min_value(self) -> float:
        # Never put the current value outside the slider range.
        return min(MIN_BILLED_PEAK_W, self.native_value or MIN_BILLED_PEAK_W)

    @property
    def native_max_value(self) -> float:
        api_max = self._set_points.get("max_charge_rate") or FALLBACK_MAX_CAP_W
        return max(api_max, self.native_value or 0)

    async def async_set_native_value(self, value: float) -> None:
        cap_w = int(round(value))
        if not await self.coordinator.set_cap(cap_w):
            _LOGGER.error("Failed to set peak power (cap) to %s W.", cap_w)
            return
        set_points = self._set_points
        set_points["user_setting_cap_value"] = cap_w
        set_points["user_setting_mode"] = "cap"
        self.coordinator.async_update_listeners()
        await self.coordinator.async_request_refresh()
