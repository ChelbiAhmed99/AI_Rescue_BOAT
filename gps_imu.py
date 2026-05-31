#!/usr/bin/env python3
"""
Module GPS / IMU
=================
Gère le GPS et la centrale inertielle (IMU MPU-6050).
Fournit position, cap, vitesse et orientation du bateau.
"""

import asyncio
import logging
import math
import time
from typing import Dict, Optional

logger = logging.getLogger('GPSIMU')

# Configuration I2C IMU
IMU_I2C_BUS     = 1
IMU_ADDRESS     = 0x68  # MPU-6050 / MPU-9250
GYRO_SCALE      = 131.0  # LSB/(°/s) pour ±250°/s
ACCEL_SCALE     = 16384.0  # LSB/g pour ±2g

# Configuration UART GPS
GPS_UART_PORT   = '/dev/ttyAMA0'
GPS_BAUDRATE    = 9600


class GPSIMU:
    """Interface GPS + IMU pour la navigation du bateau."""

    def __init__(self):
        self._gps_serial = None
        self._imu_bus = None
        self._current_position = {'lat': 0.0, 'lon': 0.0, 'alt': 0.0}
        self._current_heading = 0.0
        self._current_speed = 0.0
        self._heading_filter = 0.0
        self._imu_initialized = False
        self._gps_fixed = False
        self._gps_task = None

    async def initialize(self):
        """Initialise GPS et IMU."""
        logger.info("Initialisation GPS/IMU...")
        await self._init_imu()
        await self._init_gps()
        # Démarrer la lecture GPS en arrière-plan
        self._gps_task = asyncio.create_task(self._gps_reader_loop())
        logger.info("GPS/IMU initialisés.")

    async def _init_imu(self):
        """Initialise le MPU-6050 via I2C."""
        try:
            import smbus2
            self._imu_bus = smbus2.SMBus(IMU_I2C_BUS)
            
            # Réveiller le MPU-6050 (sortir du sleep)
            self._imu_bus.write_byte_data(IMU_ADDRESS, 0x6B, 0x00)
            await asyncio.sleep(0.1)
            
            # Configuration gyro ±250°/s
            self._imu_bus.write_byte_data(IMU_ADDRESS, 0x1B, 0x00)
            # Configuration accéléro ±2g
            self._imu_bus.write_byte_data(IMU_ADDRESS, 0x1C, 0x00)
            # Filtre passe-bas 44Hz
            self._imu_bus.write_byte_data(IMU_ADDRESS, 0x1A, 0x03)
            
            self._imu_initialized = True
            logger.info(f"IMU MPU-6050 initialisé sur I2C bus {IMU_I2C_BUS}.")
            
        except Exception as e:
            logger.warning(f"IMU non disponible (mode simulation): {e}")

    async def _init_gps(self):
        """Initialise le module GPS UART."""
        try:
            import serial
            self._gps_serial = serial.Serial(
                port=GPS_UART_PORT,
                baudrate=GPS_BAUDRATE,
                timeout=1.0
            )
            
            # Envoyer commandes NMEA configuration
            # Activer GGA + RMC uniquement (économie bandwidth)
            gps_cmds = [
                b'$PMTK314,0,1,0,1,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0*28\r\n',
                b'$PMTK220,200*2C\r\n',  # 5Hz
            ]
            for cmd in gps_cmds:
                self._gps_serial.write(cmd)
            
            logger.info(f"GPS initialisé sur {GPS_UART_PORT} @ {GPS_BAUDRATE} bauds.")

        except Exception as e:
            logger.warning(f"GPS non disponible (mode simulation): {e}")

    async def _gps_reader_loop(self):
        """Lit le flux GPS en continu (tâche arrière-plan)."""
        while True:
            try:
                if self._gps_serial and self._gps_serial.in_waiting:
                    loop = asyncio.get_event_loop()
                    line = await loop.run_in_executor(
                        None, self._gps_serial.readline
                    )
                    self._parse_nmea(line.decode('ascii', errors='ignore').strip())
                else:
                    # Simulation GPS (si pas de matériel)
                    if not self._gps_serial:
                        self._simulate_gps()
                    await asyncio.sleep(0.2)

            except Exception as e:
                logger.debug(f"Erreur lecture GPS: {e}")
                await asyncio.sleep(1.0)

    def _parse_nmea(self, sentence: str):
        """Parse une phrase NMEA (GPRMC ou GPGGA)."""
        if not sentence.startswith('$'):
            return

        parts = sentence.split(',')
        msg_type = parts[0][1:]

        if msg_type == 'GPRMC' and len(parts) >= 10:
            if parts[2] == 'A':  # Fix valide
                self._current_position['lat'] = self._parse_lat(parts[3], parts[4])
                self._current_position['lon'] = self._parse_lon(parts[5], parts[6])
                self._current_speed = float(parts[7]) * 1.852 if parts[7] else 0  # knots->km/h
                if parts[8]:
                    self._current_heading = float(parts[8])
                self._gps_fixed = True

        elif msg_type == 'GPGGA' and len(parts) >= 10:
            if parts[6] in ('1', '2'):  # Fix GPS ou DGPS
                self._current_position['alt'] = float(parts[9]) if parts[9] else 0.0

    def _parse_lat(self, value: str, direction: str) -> float:
        """Convertit NMEA latitude en degrés décimaux."""
        if not value:
            return 0.0
        deg = float(value[:2])
        minutes = float(value[2:])
        lat = deg + minutes / 60.0
        return -lat if direction == 'S' else lat

    def _parse_lon(self, value: str, direction: str) -> float:
        """Convertit NMEA longitude en degrés décimaux."""
        if not value:
            return 0.0
        deg = float(value[:3])
        minutes = float(value[3:])
        lon = deg + minutes / 60.0
        return -lon if direction == 'W' else lon

    def _simulate_gps(self):
        """Simule un GPS (pour tests sans matériel)."""
        t = time.time() * 0.001
        self._current_position = {
            'lat': 36.8200 + math.sin(t) * 0.001,
            'lon': 10.1800 + math.cos(t) * 0.001,
            'alt': 0.0,
        }
        self._current_speed = 3.5
        self._current_heading = (t * 10) % 360
        self._gps_fixed = True

    async def _read_imu(self) -> Dict:
        """Lit les données brutes du MPU-6050."""
        if not self._imu_initialized or not self._imu_bus:
            return {'roll': 0, 'pitch': 0, 'yaw_rate': 0}

        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, self._read_imu_sync)

    def _read_imu_sync(self) -> Dict:
        """Lecture synchrone IMU (dans executor)."""
        def read_word_2c(reg):
            high = self._imu_bus.read_byte_data(IMU_ADDRESS, reg)
            low = self._imu_bus.read_byte_data(IMU_ADDRESS, reg + 1)
            val = (high << 8) + low
            return val - 65536 if val >= 0x8000 else val

        ax = read_word_2c(0x3B) / ACCEL_SCALE
        ay = read_word_2c(0x3D) / ACCEL_SCALE
        az = read_word_2c(0x3F) / ACCEL_SCALE
        gz = read_word_2c(0x47) / GYRO_SCALE  # Taux de rotation Z (yaw)

        roll  = math.degrees(math.atan2(ay, az))
        pitch = math.degrees(math.atan2(-ax, math.sqrt(ay**2 + az**2)))

        return {'roll': round(roll, 2), 'pitch': round(pitch, 2), 'yaw_rate': round(gz, 2)}

    async def get_position(self) -> Dict:
        """Retourne la position GPS actuelle."""
        return {
            'lat': round(self._current_position['lat'], 7),
            'lon': round(self._current_position['lon'], 7),
            'alt': round(self._current_position['alt'], 1),
            'fixed': self._gps_fixed,
            'speed_kmh': round(self._current_speed, 1),
        }

    async def get_heading(self) -> float:
        """Retourne le cap actuel (0-360°)."""
        imu_data = await self._read_imu()
        # Filtre complémentaire: GPS heading + IMU yaw
        alpha = 0.1
        self._heading_filter = (alpha * self._current_heading +
                                (1 - alpha) * self._heading_filter)
        return round(self._heading_filter, 1)

    async def get_full_state(self) -> Dict:
        """Retourne l'état complet GPS + IMU."""
        position = await self.get_position()
        imu = await self._read_imu()
        heading = await self.get_heading()
        return {
            **position,
            'heading': heading,
            **imu,
        }
