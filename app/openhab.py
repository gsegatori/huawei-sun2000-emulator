"""Client REST OpenHAB minimal: legge i valori degli items Deye in batch."""
from __future__ import annotations

import logging
import math
from typing import Any

import httpx

log = logging.getLogger(__name__)


NULL_STATES = {"NULL", "UNDEF", None, ""}

# Tutti gli items Deye che ci servono dal binding modbus su OpenHAB.
DEYE_ITEMS = [
    # Inverter (AC output) — sui registri 627-636 lato Deye
    "DeyeModbusInverterAVoltage",
    "DeyeModbusInverterBVoltage",
    "DeyeModbusInverterCVoltage",
    "DeyeModbusInverterACurrent",
    "DeyeModbusInverterBCurrent",
    "DeyeModbusInverterCCurrent",
    "DeyeModbusInverterAPower",
    "DeyeModbusInverterBPower",
    "DeyeModbusInverterCPower",
    "DeyeModbusInverterTotal",
    # PV (input DC)
    "DeyeModbusPv1Power",
    "DeyeModbusPv2Power",
    "DeyeModbusPvPower",
    # Energia
    "DeyeModbusProdDaily",
    "DeyeModbusProdTotal",
    "DeyeModbusProdTotalHi",
    "DeyeModbusProdTotalLo",
    # Temperature
    "DeyeModbusAcTemp",
    "DeyeModbusDcTemp",
    "DeyeModbusBatteryTemp",
    # Battery
    "DeyeModbusBatterySoc",
    # Grid (per meter virtuale 37100+)
    "DeyeModbusGridAPower",
    "DeyeModbusGridBPower",
    "DeyeModbusGridCPower",
    "DeyeModbusGridACurrent",
    "DeyeModbusGridBCurrent",
    "DeyeModbusGridCCurrent",
    "DeyeModbusGridTotal",
    # Consumo casa
    "DeyeModbusLoadTotal",
]


# MOCK NOTTE (verifica regressione): scenario di ieri sera con scarica
# batteria. Conferma che la NUOVA formula universale AC_mock=|batt|/2
# produce lo stesso risultato della vecchia (PV+AC)/2 quando PV=0.
#
# Scenario:
#   PV = 0, AC_real = 2000, batt_real = -2000 (scarica), Grid = 0, Load = 2000
#   AC_mock = |-2000|/2 = 1000 (stesso valore della vecchia formula)
#
# Predizioni Viaris (matching ieri sera):
#   Solar = 0 kW, Battery = 2.0 kW Discharging, Home = 2.0 kW, Rete = 0, SoC = 50%
MOCK_ITEMS: dict[str, float] = {
    "DeyeModbusPv1Power": 0.0,
    "DeyeModbusPv2Power": 0.0,
    "DeyeModbusPvPower": 0.0,
    "DeyeModbusInverterAPower": 670.0,
    "DeyeModbusInverterBPower": 670.0,
    "DeyeModbusInverterCPower": 660.0,
    "DeyeModbusInverterTotal": 2000.0,
    "DeyeModbusInverterACurrent": 2.9,
    "DeyeModbusInverterBCurrent": 2.9,
    "DeyeModbusInverterCCurrent": 2.9,
    "DeyeModbusInverterAVoltage": 230.0,
    "DeyeModbusInverterBVoltage": 230.0,
    "DeyeModbusInverterCVoltage": 230.0,
    "DeyeModbusGridTotal": 0.0,
    "DeyeModbusGridAPower": 0.0,
    "DeyeModbusGridBPower": 0.0,
    "DeyeModbusGridCPower": 0.0,
    "DeyeModbusGridACurrent": 0.0,
    "DeyeModbusGridBCurrent": 0.0,
    "DeyeModbusGridCCurrent": 0.0,
    "DeyeModbusLoadTotal": 2000.0,
    "DeyeModbusBatterySoc": 50.0,
    "DeyeModbusBatteryTemp": 28.0,
    "DeyeModbusAcTemp": 35.0,
    "DeyeModbusDcTemp": 45.0,
    "DeyeModbusProdDaily": 12.34,
    "DeyeModbusProdTotal": 1.234,
}


def parse_number(raw: Any) -> float | None:
    """Best-effort: ritorna None se NULL/UNDEF/empty/non-numeric."""
    if raw in NULL_STATES:
        return None
    if isinstance(raw, (int, float)):
        v = float(raw)
        return v if math.isfinite(v) else None
    try:
        s = str(raw).strip()
        if s in NULL_STATES:
            return None
        first = s.split()[0]
        v = float(first)
        return v if math.isfinite(v) else None
    except (ValueError, IndexError):
        return None


class OpenHabClient:
    def __init__(self, base_url: str, timeout_s: float = 5.0) -> None:
        self._base = base_url.rstrip("/")
        self._client = httpx.AsyncClient(timeout=timeout_s)
        self._wanted = set(DEYE_ITEMS)

    async def close(self) -> None:
        await self._client.aclose()

    async def fetch_all(self) -> dict[str, float | None]:
        """Una sola chiamata batch a /rest/items, filtra i wanted, parsifica.

        Ritorna dict {item_name: float_or_None}. Items missing dall'OH non
        appaiono nel dict.
        """
        url = f"{self._base}/rest/items"
        resp = await self._client.get(url, params={"fields": "name,state"})
        resp.raise_for_status()
        payload = resp.json()
        out: dict[str, float | None] = {}
        for it in payload:
            name = it.get("name")
            if name in self._wanted:
                out[name] = parse_number(it.get("state"))
        return out


# Home Assistant: stessi valori di openHAB, letti dalle entita' del pacchetto modbus "deye"
# (config di HA, packages/deye.yaml). Chiave = nome dell'item openHAB usato da tutto il resto
# del codice, valore = entity_id in HA. Le conversioni (/10, /100, temperature) le fa gia' HA,
# con le stesse formule dei transform JS di openHAB, quindi i numeri arrivano identici.
HA_ENTITY_MAP: dict[str, str] = {
    "DeyeModbusInverterAVoltage": "sensor.deye_inverter_a_voltage",
    "DeyeModbusInverterBVoltage": "sensor.deye_inverter_b_voltage",
    "DeyeModbusInverterCVoltage": "sensor.deye_inverter_c_voltage",
    "DeyeModbusInverterACurrent": "sensor.deye_inverter_a_current",
    "DeyeModbusInverterBCurrent": "sensor.deye_inverter_b_current",
    "DeyeModbusInverterCCurrent": "sensor.deye_inverter_c_current",
    "DeyeModbusInverterAPower": "sensor.deye_inverter_a_power",
    "DeyeModbusInverterBPower": "sensor.deye_inverter_b_power",
    "DeyeModbusInverterCPower": "sensor.deye_inverter_c_power",
    "DeyeModbusInverterTotal": "sensor.deye_inverter_tot_power",
    "DeyeModbusPv1Power": "sensor.deye_pv1_power",
    "DeyeModbusPv2Power": "sensor.deye_pv2_power",
    "DeyeModbusPvPower": "sensor.deye_pv_power",
    "DeyeModbusProdDaily": "sensor.deye_day_production",
    "DeyeModbusProdTotal": "sensor.deye_total_production",
    "DeyeModbusProdTotalHi": "sensor.deye_total_production_high",
    "DeyeModbusProdTotalLo": "sensor.deye_total_production_low",
    "DeyeModbusAcTemp": "sensor.deye_ac_temperature",
    "DeyeModbusDcTemp": "sensor.deye_dc_temperature",
    "DeyeModbusBatteryTemp": "sensor.deye_battery_temperature",
    "DeyeModbusBatterySoc": "sensor.deye_battery_soc",
    "DeyeModbusGridAPower": "sensor.deye_grid_a_power",
    "DeyeModbusGridBPower": "sensor.deye_grid_b_power",
    "DeyeModbusGridCPower": "sensor.deye_grid_c_power",
    "DeyeModbusGridACurrent": "sensor.deye_grid_a_current",
    "DeyeModbusGridBCurrent": "sensor.deye_grid_b_current",
    "DeyeModbusGridCCurrent": "sensor.deye_grid_c_current",
    "DeyeModbusGridTotal": "sensor.deye_grid_tot_power",
    "DeyeModbusLoadTotal": "sensor.deye_load_tot_power",
}
assert set(HA_ENTITY_MAP) == set(DEYE_ITEMS), "HA_ENTITY_MAP deve coprire tutti i DEYE_ITEMS"

HA_NULL_STATES = {"unavailable", "unknown"}


class HomeAssistantClient:
    """Stessa interfaccia di OpenHabClient, ma legge dalla REST di Home Assistant.

    Una sola GET /api/states (come la batch /rest/items di openHAB), poi filtra le entita'
    mappate e restituisce il dict con i nomi degli item openHAB, cosi' il resto
    dell'emulatore non cambia.
    """

    def __init__(self, base_url: str, token: str, timeout_s: float = 5.0) -> None:
        self._base = base_url.rstrip("/")
        self._client = httpx.AsyncClient(
            timeout=timeout_s, headers={"Authorization": f"Bearer {token}"})
        self._by_entity = {eid: item for item, eid in HA_ENTITY_MAP.items()}

    async def close(self) -> None:
        await self._client.aclose()

    async def fetch_all(self) -> dict[str, float | None]:
        resp = await self._client.get(f"{self._base}/api/states")
        resp.raise_for_status()
        out: dict[str, float | None] = {}
        for st in resp.json():
            item = self._by_entity.get(st.get("entity_id"))
            if item is None:
                continue
            raw = st.get("state")
            out[item] = None if raw in HA_NULL_STATES else parse_number(raw)
        return out
