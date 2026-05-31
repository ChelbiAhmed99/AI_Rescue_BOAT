#!/usr/bin/env python3
"""
Bateau Autonome de Sauvetage — Système Principal
=================================================
Matériel:
  - Raspberry Pi 4 (4GB)
  - Caméra Pi Camera v2 (CSI)
  - GPS NEO-6M (UART)
  - IMU MPU-6050 (I2C)
  - Moteur Brushless 2212 1000KV + ESC 30A
  - Servo MG996R
  - RGB LED Module
  - Buzzer actif 5V
  - Batterie LiPo 3S 11.1V 5200mAh + MCP3008 ADC
  - Régulateur LM2596 (5V pour RPi)
"""

import asyncio
import logging
import signal
import sys
from datetime import datetime

from camera_ai       import CameraAI
from motor_controller import MotorController
from gps_imu         import GPSIMU
from communication   import CommunicationServer
from audio_alert     import AudioAlert
from battery_monitor import BatteryMonitor   # ← Remplace solar_monitor

# ── Seuils batterie LiPo 3S ────────────────────────────────────
VOLTAGE_LOW      = 10.5   # Alerte (3.5V/cell)
VOLTAGE_CRITICAL = 9.9    # Arrêt d'urgence (3.3V/cell)

# ── Logging ────────────────────────────────────────────────────
import os
os.makedirs('/var/log/bateau', exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(name)s: %(message)s',
    handlers=[
        logging.FileHandler('/var/log/bateau/system.log'),
        logging.StreamHandler(sys.stdout),
    ]
)
logger = logging.getLogger('BateauPrincipal')


class BateauSauvetage:
    """Contrôleur principal du bateau de sauvetage autonome."""

    def __init__(self):
        self.running          = False
        self.mission_active   = False
        self.victim_detected  = False
        self.current_position = None
        self.mission_target   = None
        self.home_position    = None

        # Sous-systèmes
        self.camera_ai = CameraAI()
        self.motors    = MotorController()
        self.gps_imu   = GPSIMU()
        self.comm      = CommunicationServer()
        self.audio     = AudioAlert()
        self.battery   = BatteryMonitor()     # ← MCP3008 ADC

    # ── Initialisation ─────────────────────────────────────────
    async def initialize(self) -> bool:
        try:
            logger.info("=== Démarrage Bateau de Sauvetage ===")

            await self.battery.initialize()     # MCP3008 en premier
            await self.gps_imu.initialize()
            await self.motors.initialize()
            await self.camera_ai.initialize()
            await self.comm.initialize()
            await self.audio.initialize()

            # Vérifier tension batterie avant de démarrer
            bat = await self.battery.get_status()
            voltage = bat['battery_voltage']
            logger.info(f"Batterie LiPo 3S: {voltage:.2f}V ({bat['battery_percent']:.0f}%)")
            if voltage < VOLTAGE_CRITICAL:
                logger.error(f"Batterie trop faible ({voltage:.2f}V) pour démarrer!")
                return False

            # Mémoriser position de base
            pos = await self.gps_imu.get_position()
            if pos['fixed']:
                self.home_position = {'lat': pos['lat'], 'lon': pos['lon']}
                logger.info(f"Base mémorisée: {self.home_position}")

            await self.motors.set_led('green')
            await self.audio.play_startup_sound()
            logger.info("✓ Tous les sous-systèmes prêts.")
            return True

        except Exception as e:
            logger.error(f"Erreur init: {e}", exc_info=True)
            return False

    # ── Boucle principale ──────────────────────────────────────
    async def run(self):
        if not await self.initialize():
            logger.error("Initialisation échouée. Arrêt.")
            return

        self.running = True
        logger.info("Bateau en attente de mission…")

        try:
            await asyncio.gather(
                self._telemetry_loop(),
                self._ai_detection_loop(),
                self._navigation_loop(),
                self._communication_loop(),
                self._safety_loop(),
            )
        except asyncio.CancelledError:
            logger.info("Arrêt propre.")
        finally:
            await self.shutdown()

    # ── Télémétrie (1 Hz) ──────────────────────────────────────
    async def _telemetry_loop(self):
        while self.running:
            try:
                position   = await self.gps_imu.get_full_state()
                battery    = await self.battery.get_status()
                motor_data = await self.motors.get_status()

                telemetry = {
                    "timestamp":       datetime.now().isoformat(),
                    "position":        position,
                    "battery":         battery,
                    "motors":          motor_data,
                    "mission_active":  self.mission_active,
                    "victim_detected": self.victim_detected,
                    "home_position":   self.home_position,
                    "mission_target":  self.mission_target,
                }
                await self.comm.send_telemetry(telemetry)
                await asyncio.sleep(1.0)
            except Exception as e:
                logger.error(f"Télémétrie: {e}")
                await asyncio.sleep(2.0)

    # ── Détection IA (10 FPS) ──────────────────────────────────
    async def _ai_detection_loop(self):
        while self.running:
            try:
                frame, detections = await self.camera_ai.detect_victims()
                if detections:
                    best = max(detections, key=lambda d: d['confidence'])
                    if best['confidence'] > 0.75:
                        await self._handle_victim_detected(best, frame)
                await asyncio.sleep(0.1)
            except Exception as e:
                logger.error(f"Détection IA: {e}")
                await asyncio.sleep(1.0)

    async def _handle_victim_detected(self, detection, frame):
        if self.victim_detected:
            return
        self.victim_detected = True
        pos = await self.gps_imu.get_position()

        logger.warning(f"⚠ VICTIME DÉTECTÉE! Conf={detection['confidence']:.1%} Pos={pos}")
        await self.motors.set_led('red')
        await self.audio.play_victim_alert()
        await self.motors.activate_leds_emergency()

        await self.comm.send_alert({
            "type":        "victim_detected",
            "confidence":  detection['confidence'],
            "bbox":        detection['bbox'],
            "position":    pos,
            "frame_base64": frame,
            "timestamp":   datetime.now().isoformat(),
        })

    # ── Navigation autonome (5 Hz) ─────────────────────────────
    async def _navigation_loop(self):
        while self.running:
            try:
                if self.mission_active and self.mission_target:
                    pos     = await self.gps_imu.get_position()
                    heading = await self.gps_imu.get_heading()
                    bearing, dist = self._calculate_navigation(pos, self.mission_target)

                    if dist < 2.0:
                        logger.info("✓ DESTINATION ATTEINTE!")
                        await self.motors.stop()
                        await self.motors.set_led('blue')
                        await self.audio.play_arrival_sound()
                        await self.comm.send_status("arrived_at_victim")
                        self.mission_active  = False
                        self.victim_detected = False
                    else:
                        turn  = self._calculate_turn(heading, bearing)
                        speed = min(0.7, dist / 10.0)   # max 70% moteur 2212
                        await self.motors.set_thrust_and_rudder(speed, turn)

                await asyncio.sleep(0.2)
            except Exception as e:
                logger.error(f"Navigation: {e}")
                await asyncio.sleep(1.0)

    # ── Communication (20 Hz poll) ─────────────────────────────
    async def _communication_loop(self):
        while self.running:
            try:
                command = await self.comm.receive_command()
                if command:
                    await self._process_command(command)
                await asyncio.sleep(0.05)
            except Exception as e:
                logger.error(f"Communication: {e}")
                await asyncio.sleep(1.0)

    async def _process_command(self, command: dict):
        cmd = command.get('type')
        logger.info(f"Commande: {cmd}")

        if cmd == 'confirm_rescue':
            target = command.get('target_position')
            if target:
                self.mission_target = target
                self.mission_active = True
                await self.motors.set_led('yellow')
                await self.audio.play_mission_start()
                await self.comm.send_status("mission_started", {"target": target})
                logger.info(f"Mission → cible: {target}")

        elif cmd == 'cancel_mission':
            self.mission_active  = False
            self.victim_detected = False
            self.mission_target  = None
            await self.motors.stop()
            await self.motors.set_led('green')
            await self.audio.play_mission_cancel()
            await self.comm.send_status("mission_cancelled")

        elif cmd == 'return_home':
            home = command.get('home_position') or self.home_position
            if home:
                self.mission_target = home
                self.mission_active = True
                await self.motors.set_led('yellow')
                await self.comm.send_status("returning")

        elif cmd == 'manual_control':
            speed  = float(command.get('speed',  0.0))
            rudder = float(command.get('rudder', 0.0))
            await self.motors.set_thrust_and_rudder(speed, rudder)

        elif cmd == 'emergency_stop':
            await self.motors.emergency_stop()
            self.mission_active  = False
            self.victim_detected = False

        elif cmd == 'get_snapshot':
            snap = await self.camera_ai.get_snapshot()
            if snap:
                await self.comm.send_status("snapshot", {"frame_base64": snap})

    # ── Sécurité batterie (toutes les 5 s) ─────────────────────
    async def _safety_loop(self):
        while self.running:
            try:
                bat     = await self.battery.get_status()
                voltage = bat['battery_voltage']

                if voltage < VOLTAGE_CRITICAL:
                    logger.error(f"BATTERIE CRITIQUE {voltage:.2f}V! Arrêt auto.")
                    await self.motors.emergency_stop()
                    await self.audio.play_low_battery()
                    await self.comm.send_alert({"type": "battery_critical", "voltage": voltage})
                    self.running = False

                elif voltage < VOLTAGE_LOW:
                    logger.warning(f"Batterie faible: {voltage:.2f}V ({bat['battery_percent']:.0f}%)")
                    await self.motors.set_led('yellow')
                    await self.audio.play_low_battery()
                    await self.comm.send_alert({"type": "low_battery", **bat})

                await asyncio.sleep(5.0)
            except Exception as e:
                logger.error(f"Safety: {e}")
                await asyncio.sleep(5.0)

    # ── Calculs navigation ─────────────────────────────────────
    def _calculate_navigation(self, current, target):
        import math
        R    = 6_371_000
        lat1 = math.radians(current['lat']); lon1 = math.radians(current['lon'])
        lat2 = math.radians(target['lat']);  lon2 = math.radians(target['lon'])
        dlat = lat2-lat1; dlon = lon2-lon1
        a    = math.sin(dlat/2)**2 + math.cos(lat1)*math.cos(lat2)*math.sin(dlon/2)**2
        dist = R * 2 * math.asin(math.sqrt(a))
        x    = math.sin(dlon)*math.cos(lat2)
        y    = math.cos(lat1)*math.sin(lat2) - math.sin(lat1)*math.cos(lat2)*math.cos(dlon)
        bear = math.degrees(math.atan2(x,y)) % 360
        return bear, dist

    def _calculate_turn(self, heading, target_bearing):
        err = target_bearing - heading
        if err >  180: err -= 360
        if err < -180: err += 360
        return max(-1.0, min(1.0, err / 90.0))

    # ── Arrêt propre ───────────────────────────────────────────
    async def shutdown(self):
        logger.info("Arrêt système…")
        self.running = False
        await self.motors.stop()
        await self.motors.set_led('off')
        await self.camera_ai.shutdown()
        await self.comm.shutdown()
        await self.battery.shutdown()
        logger.info("Système arrêté proprement.")


async def main():
    bateau = BateauSauvetage()
    loop   = asyncio.get_event_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, lambda: asyncio.create_task(bateau.shutdown()))
    await bateau.run()


if __name__ == '__main__':
    asyncio.run(main())
