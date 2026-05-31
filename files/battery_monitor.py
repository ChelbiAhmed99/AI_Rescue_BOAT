#!/usr/bin/env python3
"""
Moniteur Batterie LiPo 3S — MCP3008 ADC
=========================================
Lit la tension de la batterie LiPo 3S (11.1V nominale)
via le convertisseur ADC MCP3008 sur SPI.

Montage diviseur de tension (obligatoire car max LiPo=12.6V > 3.3V Vref):
  Batterie (+) ──┬── R1 (10 kΩ) ──┬── R2 (3.3 kΩ) ── GND
                 │                 │
                 │             MCP3008 CH0
                 │
               (mesure directe batterie pour alimentation)

  Facteur : V_bat = V_adc × (R1+R2)/R2 = V_adc × 4.03

GPIO SPI Raspberry Pi 4 → MCP3008:
  GPIO 11 (Pin 23, SCLK)  → CLK
  GPIO 10 (Pin 19, MOSI)  → DIN
  GPIO  9 (Pin 21, MISO)  → DOUT
  GPIO  8 (Pin 24, CE0)   → CS/SHDN
  3.3V (Pin 17)           → VDD + VREF
  GND  (Pin 25)           → DGND + AGND

Seuils LiPo 3S:
  Pleine charge  : 12.6V (4.2V/cell)
  Nominale       : 11.1V (3.7V/cell)
  Alerte faible  : 10.5V (3.5V/cell)
  Critique/cutoff: 9.9V  (3.3V/cell)
"""

import asyncio
import logging
import time
from typing import Dict

logger = logging.getLogger('BatteryMonitor')

# Diviseur de tension: R1=10kΩ, R2=3.3kΩ
VOLTAGE_DIVIDER_FACTOR = (10_000 + 3_300) / 3_300  # ≈ 4.03
MCP3008_VREF           = 3.3    # Volts
MCP3008_RESOLUTION     = 1024   # 10 bits

# Seuils LiPo 3S
VOLTAGE_FULL     = 12.6
VOLTAGE_NOMINAL  = 11.1
VOLTAGE_LOW      = 10.5   # Alerte
VOLTAGE_CRITICAL = 9.9    # Arrêt d'urgence

# SPI channel MCP3008
ADC_CHANNEL = 0   # CH0


class BatteryMonitor:
    """Surveillance batterie LiPo 3S via MCP3008 ADC SPI."""

    def __init__(self):
        self._spi         = None
        self._simulation  = False
        self._voltage     = VOLTAGE_NOMINAL
        self._percentage  = 100.0
        self._last_read   = 0.0

    async def initialize(self):
        """Initialise le bus SPI et le MCP3008."""
        logger.info("Initialisation moniteur batterie (MCP3008 SPI)...")
        try:
            import spidev
            self._spi = spidev.SpiDev()
            self._spi.open(0, 0)            # Bus 0, CE0
            self._spi.max_speed_hz = 1_350_000
            self._spi.mode = 0
            logger.info("MCP3008 SPI initialisé. Lecture tension batterie LiPo 3S.")
        except Exception as e:
            logger.warning(f"MCP3008 non disponible (simulation): {e}")
            self._simulation = True

    def _read_adc_raw(self, channel: int) -> int:
        """Lit la valeur brute 10-bit du MCP3008."""
        if not self._spi:
            return 0
        # Protocole SPI MCP3008: 3 octets
        cmd = [1, (8 + channel) << 4, 0]
        reply = self._spi.xfer2(cmd)
        return ((reply[1] & 3) << 8) | reply[2]

    def _raw_to_voltage(self, raw: int) -> float:
        """Convertit valeur ADC brute en tension batterie."""
        v_adc = (raw / MCP3008_RESOLUTION) * MCP3008_VREF
        return round(v_adc * VOLTAGE_DIVIDER_FACTOR, 2)

    def _voltage_to_percent(self, voltage: float) -> float:
        """Estime le pourcentage de charge LiPo 3S."""
        pct = (voltage - VOLTAGE_CRITICAL) / (VOLTAGE_FULL - VOLTAGE_CRITICAL) * 100
        return round(max(0.0, min(100.0, pct)), 1)

    async def read_voltage(self) -> float:
        """Lit et retourne la tension batterie (en Volts)."""
        now = time.time()
        if now - self._last_read < 1.0:
            return self._voltage  # Throttle: max 1 lecture/s

        if self._simulation:
            # Simulation: tension qui descend lentement
            import math
            self._voltage = VOLTAGE_NOMINAL + math.sin(now * 0.001) * 0.5
        else:
            loop = asyncio.get_event_loop()
            raw = await loop.run_in_executor(None, self._read_adc_raw, ADC_CHANNEL)
            self._voltage = self._raw_to_voltage(raw)

        self._percentage = self._voltage_to_percent(self._voltage)
        self._last_read  = now
        return self._voltage

    async def get_status(self) -> Dict:
        """Retourne l'état complet de la batterie."""
        voltage = await self.read_voltage()
        return {
            "battery_voltage":    voltage,
            "battery_percent":    self._percentage,
            "battery_state":      self._get_state(voltage),
            "lipo_cells":         3,
            "voltage_per_cell":   round(voltage / 3, 2),
        }

    def _get_state(self, voltage: float) -> str:
        if voltage >= VOLTAGE_FULL - 0.2:
            return "FULL"
        elif voltage >= VOLTAGE_NOMINAL:
            return "GOOD"
        elif voltage >= VOLTAGE_LOW:
            return "LOW"
        elif voltage >= VOLTAGE_CRITICAL:
            return "CRITICAL"
        else:
            return "EMPTY"

    async def shutdown(self):
        if self._spi:
            self._spi.close()
            logger.info("MCP3008 SPI fermé.")
