#!/usr/bin/env python3
"""
Module GPS / IMU
=================
GPS NEO-6M (UART NMEA) + IMU MPU-6050 (I2C).

Câblage:
  GPS NEO-6M:
    VCC  → 3.3V (Pin 1)        ← IMPORTANT: NEO-6M tolère 3.3V et 5V
    GND  → GND  (Pin 6)
    TX   → GPIO 15 RX (Pin 10) ← RPi reçoit depuis GPS
    RX   → GPIO 14 TX (Pin 8)  ← RPi envoie vers GPS (optionnel)

  MPU-6050:
    VCC  → 3.3V (Pin 1)
    GND  → GND  (Pin 9)
    SDA  → GPIO 2 (Pin 3)
    SCL  → GPIO 3 (Pin 5)
    AD0  → GND (adresse 0x68)
"""

import asyncio
import logging
import math
import time
from typing import Dict, Optional

logger = logging.getLogger('GPSIMU')

# GPS NEO-6M
GPS_UART_PORT = '/dev/serial0'   # alias vers /dev/ttyAMA0 ou /dev/ttyS0
GPS_BAUDRATE  = 9600             # NEO-6M défaut 9600 bauds

# IMU MPU-6050 I2C
IMU_I2C_BUS   = 1
IMU_ADDRESS   = 0x68
GYRO_SCALE    = 131.0
ACCEL_SCALE   = 16384.0


class GPSIMU:
    """Interface GPS NEO-6M + IMU MPU-6050."""

    def __init__(self):
        self._gps_serial      = None
        self._imu_bus         = None
        self._current_position = {'lat': 0.0, 'lon': 0.0, 'alt': 0.0}
        self._current_heading  = 0.0
        self._current_speed    = 0.0
        self._heading_filter   = 0.0
        self._imu_initialized  = False
        self._gps_fixed        = False
        self._gps_task         = None

    async def initialize(self):
        logger.info("Initialisation GPS NEO-6M + IMU MPU-6050...")
        await self._init_imu()
        await self._init_gps()
        self._gps_task = asyncio.create_task(self._gps_reader_loop())
        logger.info("GPS/IMU initialisés.")

    async def _init_imu(self):
        try:
            import smbus2
            self._imu_bus = smbus2.SMBus(IMU_I2C_BUS)
            self._imu_bus.write_byte_data(IMU_ADDRESS, 0x6B, 0x00)  # Wake up
            await asyncio.sleep(0.1)
            self._imu_bus.write_byte_data(IMU_ADDRESS, 0x1B, 0x00)  # Gyro ±250°/s
            self._imu_bus.write_byte_data(IMU_ADDRESS, 0x1C, 0x00)  # Accel ±2g
            self._imu_bus.write_byte_data(IMU_ADDRESS, 0x1A, 0x03)  # DLPF 44Hz
            self._imu_initialized = True
            logger.info("MPU-6050 initialisé (I2C 0x68).")
        except Exception as e:
            logger.warning(f"MPU-6050 non détecté: {e}")

    async def _init_gps(self):
        try:
            import serial as pyserial
            self._gps_serial = pyserial.Serial(
                port=GPS_UART_PORT,
                baudrate=GPS_BAUDRATE,
                timeout=1.0
            )
            # NEO-6M: activer GGA + RMC à 5Hz
            cmds = [
                b'$PUBX,40,GLL,0,0,0,0*5C\r\n',  # Désactiver GLL
                b'$PUBX,40,GSV,0,0,0,0*59\r\n',  # Désactiver GSV
                b'$PUBX,40,GSA,0,0,0,0*4E\r\n',  # Désactiver GSA
                b'$PUBX,40,VTG,0,0,0,0*5E\r\n',  # Désactiver VTG
                b'$PMTK220,200*2C\r\n',           # Taux 5Hz
            ]
            for cmd in cmds:
                self._gps_serial.write(cmd)
                await asyncio.sleep(0.05)
            logger.info(f"GPS NEO-6M initialisé sur {GPS_UART_PORT} @ {GPS_BAUDRATE}.")
        except Exception as e:
            logger.warning(f"GPS NEO-6M non disponible (simulation): {e}")

    async def _gps_reader_loop(self):
        while True:
            try:
                if self._gps_serial and self._gps_serial.in_waiting:
                    loop = asyncio.get_event_loop()
                    line = await loop.run_in_executor(None, self._gps_serial.readline)
                    self._parse_nmea(line.decode('ascii', errors='ignore').strip())
                else:
                    if not self._gps_serial:
                        self._simulate_gps()
                    await asyncio.sleep(0.2)
            except Exception as e:
                logger.debug(f"GPS read error: {e}")
                await asyncio.sleep(1.0)

    def _parse_nmea(self, sentence: str):
        if not sentence.startswith('$'):
            return
        parts    = sentence.split(',')
        msg_type = parts[0][1:]

        if msg_type in ('GPRMC', 'GNRMC') and len(parts) >= 10:
            if parts[2] == 'A':
                self._current_position['lat'] = self._parse_lat(parts[3], parts[4])
                self._current_position['lon'] = self._parse_lon(parts[5], parts[6])
                self._current_speed  = float(parts[7]) * 1.852 if parts[7] else 0
                if parts[8]:
                    self._current_heading = float(parts[8])
                self._gps_fixed = True

        elif msg_type in ('GPGGA', 'GNGGA') and len(parts) >= 10:
            if parts[6] in ('1', '2'):
                self._current_position['alt'] = float(parts[9]) if parts[9] else 0.0

    def _parse_lat(self, value: str, direction: str) -> float:
        if not value: return 0.0
        lat = float(value[:2]) + float(value[2:]) / 60.0
        return -lat if direction == 'S' else lat

    def _parse_lon(self, value: str, direction: str) -> float:
        if not value: return 0.0
        lon = float(value[:3]) + float(value[3:]) / 60.0
        return -lon if direction == 'W' else lon

    def _simulate_gps(self):
        t = time.time() * 0.001
        self._current_position = {
            'lat': 36.8200 + math.sin(t) * 0.001,
            'lon': 10.1800 + math.cos(t) * 0.001,
            'alt': 0.0,
        }
        self._current_speed   = 3.5
        self._current_heading = (t * 10) % 360
        self._gps_fixed       = True

    async def _read_imu(self) -> Dict:
        if not self._imu_initialized:
            return {'roll': 0, 'pitch': 0, 'yaw_rate': 0}
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, self._read_imu_sync)

    def _read_imu_sync(self) -> Dict:
        def rw(reg):
            h = self._imu_bus.read_byte_data(IMU_ADDRESS, reg)
            l = self._imu_bus.read_byte_data(IMU_ADDRESS, reg + 1)
            v = (h << 8) | l
            return v - 65536 if v >= 0x8000 else v
        ax = rw(0x3B) / ACCEL_SCALE
        ay = rw(0x3D) / ACCEL_SCALE
        az = rw(0x3F) / ACCEL_SCALE
        gz = rw(0x47) / GYRO_SCALE
        roll  = math.degrees(math.atan2(ay, az))
        pitch = math.degrees(math.atan2(-ax, math.sqrt(ay**2 + az**2)))
        return {'roll': round(roll,2), 'pitch': round(pitch,2), 'yaw_rate': round(gz,2)}

    async def get_position(self) -> Dict:
        return {
            'lat':       round(self._current_position['lat'], 7),
            'lon':       round(self._current_position['lon'], 7),
            'alt':       round(self._current_position['alt'], 1),
            'fixed':     self._gps_fixed,
            'speed_kmh': round(self._current_speed, 1),
        }

    async def get_heading(self) -> float:
        imu = await self._read_imu()
        self._heading_filter = (0.1 * self._current_heading +
                                0.9 * self._heading_filter)
        return round(self._heading_filter, 1)

    async def get_full_state(self) -> Dict:
        pos     = await self.get_position()
        imu     = await self._read_imu()
        heading = await self.get_heading()
        return {**pos, 'heading': heading, **imu}
