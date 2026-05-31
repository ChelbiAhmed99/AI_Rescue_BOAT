#!/usr/bin/env python3
"""
Contrôleur Moteur - ESC + Servo
=================================
Gère le moteur brushless (ESC) et le servo de gouvernail
via signaux PWM depuis le Raspberry Pi 4 GPIO.
"""

import asyncio
import logging
import time
from typing import Dict

logger = logging.getLogger('MotorController')

# GPIO Raspberry Pi 4
ESC_PIN       = 18   # GPIO 18 - Signal PWM pour ESC moteur
SERVO_PIN     = 19   # GPIO 19 - Signal PWM pour servo gouvernail
LED_RED_PIN   = 21   # GPIO 21 - LEDs rouges (urgence)
LED_GREEN_PIN = 20   # GPIO 20 - LEDs vertes (normal)

# Paramètres PWM ESC (en microsecondes)
ESC_MIN_US   = 1000  # Arrêt moteur
ESC_MAX_US   = 2000  # Pleine puissance
ESC_NEUTRAL  = 1500  # Position neutre (moteur arrêté)
ESC_ARM_US   = 1000  # Signal d'armement

# Paramètres servo gouvernail (en microsecondes)
SERVO_CENTER  = 1500  # Gouvernail droit
SERVO_LEFT    = 1100  # Gouvernail plein gauche
SERVO_RIGHT   = 1900  # Gouvernail plein droite

PWM_FREQ = 50  # 50 Hz standard pour servos/ESC


class MotorController:
    """Contrôle l'ESC brushless et le servo gouvernail."""

    def __init__(self):
        self.esc_pwm = None
        self.servo_pwm = None
        self.led_red = None
        self.led_green = None
        self._current_speed = 0.0
        self._current_rudder = 0.0
        self._armed = False
        self._emergency_stop = False

    async def initialize(self):
        """Initialise GPIO et arme l'ESC."""
        logger.info("Initialisation des moteurs...")

        try:
            import RPi.GPIO as GPIO
            GPIO.setmode(GPIO.BCM)
            GPIO.setwarnings(False)

            # Configuration ESC
            GPIO.setup(ESC_PIN, GPIO.OUT)
            self.esc_pwm = GPIO.PWM(ESC_PIN, PWM_FREQ)
            self.esc_pwm.start(self._us_to_duty(ESC_MIN_US))

            # Configuration Servo
            GPIO.setup(SERVO_PIN, GPIO.OUT)
            self.servo_pwm = GPIO.PWM(SERVO_PIN, PWM_FREQ)
            self.servo_pwm.start(self._us_to_duty(SERVO_CENTER))

            # Configuration LEDs
            for pin in [LED_RED_PIN, LED_GREEN_PIN]:
                GPIO.setup(pin, GPIO.OUT)
                GPIO.output(pin, GPIO.LOW)

            self.led_red = LED_RED_PIN
            self.led_green = LED_GREEN_PIN

            # Armement de l'ESC
            await self._arm_esc()
            logger.info("Moteurs initialisés et ESC armé.")

        except ImportError:
            logger.warning("RPi.GPIO non disponible - Mode simulation activé")
            self._simulation_mode = True

    async def _arm_esc(self):
        """Procédure d'armement de l'ESC."""
        logger.info("Armement de l'ESC...")
        # Signal minimum pendant 2 secondes
        await self._set_esc_us(ESC_MIN_US)
        await asyncio.sleep(2.0)
        self._armed = True
        logger.info("ESC armé avec succès.")

    async def set_thrust_and_rudder(self, speed: float, rudder: float):
        """
        Définit la poussée et le gouvernail.
        
        Args:
            speed: Vitesse de 0.0 (arrêt) à 1.0 (pleine puissance)
            rudder: Gouvernail de -1.0 (gauche) à +1.0 (droite)
        """
        if self._emergency_stop:
            return

        speed = max(0.0, min(1.0, speed))
        rudder = max(-1.0, min(1.0, rudder))

        self._current_speed = speed
        self._current_rudder = rudder

        # Convertir en microsecondes
        esc_us = int(ESC_MIN_US + speed * (ESC_MAX_US - ESC_MIN_US))
        
        if rudder >= 0:
            servo_us = int(SERVO_CENTER + rudder * (SERVO_RIGHT - SERVO_CENTER))
        else:
            servo_us = int(SERVO_CENTER + rudder * (SERVO_CENTER - SERVO_LEFT))

        await self._set_esc_us(esc_us)
        await self._set_servo_us(servo_us)

    async def stop(self):
        """Arrête le moteur et centre le gouvernail."""
        self._current_speed = 0.0
        self._current_rudder = 0.0
        await self._set_esc_us(ESC_NEUTRAL)
        await self._set_servo_us(SERVO_CENTER)
        logger.info("Moteur arrêté.")

    async def emergency_stop(self):
        """Arrêt d'urgence immédiat."""
        logger.warning("ARRÊT D'URGENCE!")
        self._emergency_stop = True
        await self._set_esc_us(ESC_MIN_US)
        await self._set_servo_us(SERVO_CENTER)
        await self.activate_leds_emergency()

    async def activate_leds_emergency(self):
        """Active le clignotement d'urgence des LEDs rouges."""
        asyncio.create_task(self._blink_leds())

    async def _blink_leds(self, duration: float = 30.0):
        """Fait clignoter les LEDs d'urgence."""
        try:
            import RPi.GPIO as GPIO
            start = time.time()
            while time.time() - start < duration:
                GPIO.output(self.led_red, GPIO.HIGH)
                GPIO.output(self.led_green, GPIO.LOW)
                await asyncio.sleep(0.3)
                GPIO.output(self.led_red, GPIO.LOW)
                GPIO.output(self.led_green, GPIO.HIGH)
                await asyncio.sleep(0.3)
        except ImportError:
            logger.info("[SIM] Clignotement LEDs d'urgence activé.")

    async def _set_esc_us(self, microseconds: int):
        """Définit le signal PWM de l'ESC en microsecondes."""
        duty = self._us_to_duty(microseconds)
        try:
            if self.esc_pwm:
                self.esc_pwm.ChangeDutyCycle(duty)
        except Exception:
            logger.debug(f"[SIM] ESC: {microseconds}µs ({duty:.1f}%)")

    async def _set_servo_us(self, microseconds: int):
        """Définit le signal PWM du servo en microsecondes."""
        duty = self._us_to_duty(microseconds)
        try:
            if self.servo_pwm:
                self.servo_pwm.ChangeDutyCycle(duty)
        except Exception:
            logger.debug(f"[SIM] Servo: {microseconds}µs ({duty:.1f}%)")

    def _us_to_duty(self, microseconds: int) -> float:
        """Convertit microsecondes en cycle de travail PWM (%)."""
        period_us = 1_000_000 / PWM_FREQ  # 20000 µs pour 50Hz
        return (microseconds / period_us) * 100

    async def get_status(self) -> Dict:
        """Retourne l'état actuel des moteurs."""
        return {
            "speed": round(self._current_speed, 3),
            "rudder": round(self._current_rudder, 3),
            "armed": self._armed,
            "emergency_stop": self._emergency_stop,
            "esc_us": int(ESC_MIN_US + self._current_speed * (ESC_MAX_US - ESC_MIN_US)),
        }

    def __del__(self):
        """Nettoyage GPIO à la destruction."""
        try:
            import RPi.GPIO as GPIO
            if self.esc_pwm:
                self.esc_pwm.stop()
            if self.servo_pwm:
                self.servo_pwm.stop()
            GPIO.cleanup()
        except Exception:
            pass
