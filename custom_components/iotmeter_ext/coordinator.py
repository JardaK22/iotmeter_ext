"""Module for IoTMeter integration in Home Assistant."""

from datetime import timedelta
import logging
import time
from typing import Any

from homeassistant.helpers.translation import (
    async_get_translations,
)
from homeassistant.helpers.update_coordinator import (
    DataUpdateCoordinator,
    UpdateFailed,
)

from .iotmeter_api import IoTMeterAPI, IotMeterAPIError
from .const import DOMAIN
from .sensor import (
    PowerSensor,
    CurrentSensor,
    VoltageSensor,
    PowerFactorSensor,
    EVSEStateSensor,
    EVSECurrentSensor,
)

SCAN_INTERVAL = 5
DATA_CACHE_TTL = 30

_LOGGER = logging.getLogger(__name__)


class IotMeterDataUpdateCoordinator(DataUpdateCoordinator):
    """Class to manage fetching data from the IoTMeter API."""

    def __init__(self, hass, ip_address, port, entry):
        """Initialize the data update coordinator."""
        self.ip_address = ip_address
        self.port = port
        self.setting_read: bool = False
        self.entities_added: bool = False
        # Nový flag pro kontrolu, zda byly entity už přidány
        self.async_add_sensor_entities = None
        self.entities = []
        self.number_of_evse: int = 0
        self.is_smartmodul = False
        # Default: False pro podporu EVSE
        self.api = IoTMeterAPI(ip_address, port)
        self._entry = entry
        self._last_successful_data: dict[str, Any] | None = None
        self._last_successful_data_time: float | None = None

        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(seconds=SCAN_INTERVAL),
        )

    def update_ip_port(self, ip_address, port):
        """Update IP address and port."""
        self.ip_address = ip_address
        self.port = port
        self.api = IoTMeterAPI(ip_address, port)
        self.is_smartmodul = False
        self._last_successful_data = None
        self._last_successful_data_time = None

    async def async_write_setting(self, variable: str, value: Any) -> None:
        """Write a setting to IoTMeter and refresh coordinator data."""
        await self.api.update_setting(variable, value)
        await self.async_request_refresh()

    async def _async_update_data(self):
        """Fetch data from API."""
        try:
            data = await self.api.fetch_all_data(self.is_smartmodul)
            self._last_successful_data = data
            self._last_successful_data_time = time.monotonic()

            # Zachováme počet EVSE, pokud ho odpověď neobsahuje.
            number_of_evse = data.get("NUMBER_OF_EVSE", self.number_of_evse)

            if "TYPE" in data:
                if data["TYPE"] == "2":
                    self.is_smartmodul = True
                elif "inp,EVSE1" in data:
                    self.is_smartmodul = False

            # Entity odstraníme pouze pokud se počet EVSE skutečně změnil
            # (ne když jen chybí data)
            if not self.setting_read or (
                self.number_of_evse != number_of_evse
                and self.setting_read
                and "NUMBER_OF_EVSE" in data
            ):
                self.number_of_evse = number_of_evse
                await self.remove_entities()
                self.entities_added = False  # Reset flag při odstranění entit

            # Entity přidáme jen jednou
            if self.async_add_sensor_entities and not self.entities_added:
                self.setting_read = True
                await self.add_sensor_entities()
                self.entities_added = True
                # Nastavíme flag, aby se entity nepřidávaly znovu

            return data

        except IotMeterAPIError as err:
            if (
                self._last_successful_data is not None
                and self._last_successful_data_time is not None
            ):
                cache_age = time.monotonic() - self._last_successful_data_time
                if cache_age <= DATA_CACHE_TTL:
                    _LOGGER.warning(
                        "Error fetching data: %s, using cached data "
                        "(%.1f seconds old)",
                        err,
                        cache_age,
                    )
                    return self._last_successful_data

                _LOGGER.warning(
                    "Error fetching data: %s; cached data expired "
                    "(%.1f seconds old)",
                    err,
                    cache_age,
                )
            else:
                _LOGGER.warning("Error fetching data: %s; no cached data", err)

            raise UpdateFailed(
                f"Error fetching data: {err}"
            ) from err

    async def add_sensor_entities(self):
        """Add sensor entities to Home Assistant."""
        _LOGGER.debug("Adding sensor entities...")
        translations = await async_get_translations(
            self.hass,
            self.hass.config.language,
            "entity"
        )

        # Předáváme entry_id ze složky _entry pro tvorbu unikátního ID
        entry_id = self._entry.entry_id

        # Základní senzory pro výkon, proud, napětí a účiník
        self.entities = [
            PowerSensor(
                self,
                entry_id,
                "P1",
                translations,
                "W",
                "P1",
            ),
            PowerSensor(
                self,
                entry_id,
                "P2",
                translations,
                "W",
                "P2",
            ),
            PowerSensor(
                self,
                entry_id,
                "P3",
                translations,
                "W",
                "P3",
            ),
            PowerSensor(
                self,
                entry_id,
                "S1",
                translations,
                "W",
                "S1",
            ),
            PowerSensor(
                self,
                entry_id,
                "S2",
                translations,
                "W",
                "S2",
            ),
            PowerSensor(
                self,
                entry_id,
                "S3",
                translations,
                "W",
                "S3",
            ),
            CurrentSensor(
                self,
                entry_id,
                "I1",
                translations,
                "A",
                "I1",
            ),
            CurrentSensor(
                self,
                entry_id,
                "I2",
                translations,
                "A",
                "I2",
            ),
            CurrentSensor(
                self,
                entry_id,
                "I3",
                translations,
                "A",
                "I3",
            ),
            VoltageSensor(
                self,
                entry_id,
                "U1",
                translations,
                "V",
                "U1",
            ),
            VoltageSensor(
                self,
                entry_id,
                "U2",
                translations,
                "V",
                "U2",
            ),
            VoltageSensor(
                self,
                entry_id,
                "U3",
                translations,
                "V",
                "U3",
            ),
            PowerFactorSensor(
                self,
                entry_id,
                "F1",
                translations,
                " ",
                "F1",
            ),
            PowerFactorSensor(
                self,
                entry_id,
                "F2",
                translations,
                " ",
                "F2",
            ),
            PowerFactorSensor(
                self,
                entry_id,
                "F3",
                translations,
                " ",
                "F3",
            ),
        ]

        # Přidání EVSE senzorů pro nabíječku 0
        self.entities.extend([
            EVSEStateSensor(
                self,
                entry_id,
                "EVSE State",
                translations,
                evse_index=0,
            ),
            EVSECurrentSensor(
                self,
                entry_id,
                "EVSE Output Current",
                translations,
                "ACTUAL_OUTPUT_CURRENT",
                evse_index=0,
            ),
            EVSECurrentSensor(
                self,
                entry_id,
                "EVSE Config Current",
                translations,
                "ACTUAL_CONFIG_CURRENT",
                evse_index=0,
            ),
        ])

        # Přidáme entity do Home Assistanta
        _LOGGER.debug(
            "Adding %s entities to Home Assistant", len(self.entities)
        )
        self.async_add_sensor_entities(self.entities)

    async def remove_entities(self):
        """Remove entities."""
        if self.entities:
            _LOGGER.debug("Removing entities: %s", self.entities)
            for entity in self.entities:
                await entity.async_remove()
            self.entities = []
