#!/usr/bin/env python3
"""
Contrôleur Moteur - ESC + Servo + RGB LED
==========================================
Adapté pour:
  - Moteur Brushless 2212 1000KV via ESC 30A
  - Servo MG996R gouvernail
  - RGB LED Module (annode commune ou cathode commune)
  - Buzzer actif 5V

GPIO Raspberry Pi 4:
  GPIO 18 (Pin 12)  → Signal ESC
  GPIO 19 (Pin 35)  → Signal Servo MG996R
  GPIO 20 (Pin 38)  → RGB LED Rouge
  GPIO 21 (Pin 40)  → RGB LED Vert
  GPIO 16 (Pin 36)  → RGB LED Bleu
  GPIO 17 (Pin 11)  → Buzzer actif 5V
"""

import asyncio
import logging
import time
from typing import Dict

logger = logging.getLogger('MotorController')

# ── Pins GPIO ──────────────────────────────────────────────────
ESC_PIN       = 18   # GPIO 18 - Signal PWM ESC
SERVO_PIN     = 19   # GPIO 19 - Signal PWM Servo MG996R
LED_RED_PIN   = 20   # GPIO 20 - RGB LED Rouge
LED_GREEN_PIN = 21   # GPIO 21 - RGB LED Vert
LED_BLUE_PIN  = 16   # GPIO 16 - RGB LED Bleu
BUZZER_PIN    = 17   # GPIO 17 - Buzzer actif 5V

# ── Paramètres PWM ESC (µs) ─────────────────────────────────
ESC_MIN_US  = 1000   # Arrêt / armement
ESC_MAX_US  = 2000   # Pleine puissance (LiPo 3S 11.1V → moteur 2212)
ESC_NEUTRAL = 1500   # Neutre
PWM_FREQ    = 50     # 50 Hz standard ESC/servo

# ── Paramètres Servo MG996R (µs) ────────────────────────────
SERVO_CENTER = 1500  # Centre (droit)
SERVO_LEFT   = 1100  # Plein gauche
SERVO_RIGHT  = 1900  # Plein droite


class MotorController:
    """Contrôle l'ESC brushless, le servo MG996R et le RGB LED."""

    def __init__(self):
        self.esc_pwm        = None
        self.servo_pwm      = None
        self._GPIO          = None
        self._simulation    = False
        self._current_speed  = 0.0
        self._current_rudder = 0.0
        self._armed          = False
        self._emergency_stop = False

    async def initialize(self):
        """Initialise GPIO, ESC, servo et LEDs."""
        logger.info("Initialisation des moteurs et LEDs...")
        try:
            import RPi.GPIO as GPIO
            self._GPIO = GPIO
            GPIO.setmode(GPIO.BCM)
            GPIO.setwarnings(False)

            # ESC
            GPIO.setup(ESC_PIN, GPIO.OUT)
            self.esc_pwm = GPIO.PWM(ESC_PIN, PWM_FREQ)
            self.esc_pwm.start(self._us_to_duty(ESC_MIN_US))

            # Servo MG996R
            GPIO.setup(SERVO_PIN, GPIO.OUT)
            self.servo_pwm = GPIO.PWM(SERVO_PIN, PWM_FREQ)
            self.servo_pwm.start(self._us_to_duty(SERVO_CENTER))

            # RGB LED + Buzzer
            for pin in [LED_RED_PIN, LED_GREEN_PIN, LED_BLUE_PIN, BUZZER_PIN]:
                GPIO.setup(pin, GPIO.OUT)
                GPIO.output(pin, GPIO.LOW)

            # Armement ESC (signal min 2 s)
            await self._arm_esc()
            await self.set_led('green')
            logger.info("Moteurs initialisés. ESC armé.")

        except ImportError:
            logger.warning("RPi.GPIO absent — Mode SIMULATION activé.")
            self._simulation = True

    async def _arm_esc(self):
        """Procédure d'armement ESC (signal 1000 µs pendant 2 s)."""
        logger.info("Armement ESC 30A...")
        await self._set_esc_us(ESC_MIN_US)
        await asyncio.sleep(2.0)
        self._armed = True
        logger.info("ESC armé.")

    # ── Contrôle moteur + gouvernail ───────────────────────────
    async def set_thrust_and_rudder(self, speed: float, rudder: float):
        """
        speed  : 0.0 (arrêt) → 1.0 (pleine puissance)
        rudder : -1.0 (gauche) → +1.0 (droite)
        """
        if self._emergency_stop:
            return
        speed  = max(0.0, min(1.0, speed))
        rudder = max(-1.0, min(1.0, rudder))
        self._current_speed  = speed
        self._current_rudder = rudder

        esc_us = int(ESC_MIN_US + speed * (ESC_MAX_US - ESC_MIN_US))
        if rudder >= 0:
            srv_us = int(SERVO_CENTER + rudder * (SERVO_RIGHT - SERVO_CENTER))
        else:
            srv_us = int(SERVO_CENTER + rudder * (SERVO_CENTER - SERVO_LEFT))

        await self._set_esc_us(esc_us)
        await self._set_servo_us(srv_us)

    async def stop(self):
        """Arrêt moteur, gouvernail centré."""
        self._current_speed  = 0.0
        self._current_rudder = 0.0
        await self._set_esc_us(ESC_NEUTRAL)
        await self._set_servo_us(SERVO_CENTER)
        await self.set_led('green')
        logger.info("Moteur arrêté.")

    async def emergency_stop(self):
        """Arrêt d'urgence immédiat."""
        logger.warning("⚠ ARRÊT D'URGENCE!")
        self._emergency_stop = True
        await self._set_esc_us(ESC_MIN_US)
        await self._set_servo_us(SERVO_CENTER)
        asyncio.create_task(self._blink_emergency())

    # ── RGB LED ────────────────────────────────────────────────
    async def set_led(self, color: str):
        """
        Couleurs: 'green', 'red', 'blue', 'yellow', 'white', 'off'
        """
        colors = {
            'green':  (0, 1, 0),
            'red':    (1, 0, 0),
            'blue':   (0, 0, 1),
            'yellow': (1, 1, 0),
            'white':  (1, 1, 1),
            'off':    (0, 0, 0),
        }
        r, g, b = colors.get(color, (0, 0, 0))
        self._set_led_raw(r, g, b)

    def _set_led_raw(self, r: int, g: int, b: int):
        """Active les pins RGB LED directement."""
        if self._GPIO:
            self._GPIO.output(LED_RED_PIN,   self._GPIO.HIGH if r else self._GPIO.LOW)
            self._GPIO.output(LED_GREEN_PIN, self._GPIO.HIGH if g else self._GPIO.LOW)
            self._GPIO.output(LED_BLUE_PIN,  self._GPIO.HIGH if b else self._GPIO.LOW)
        else:
            logger.debug(f"[SIM] LED RGB: R={r} G={g} B={b}")

    async def activate_leds_emergency(self):
        """Lance le clignotement d'urgence (rouge + buzzer)."""
        asyncio.create_task(self._blink_emergency())

    async def _blink_emergency(self, duration: float = 30.0):
        """Clignote rouge + bips buzzer pendant `duration` secondes."""
        start = time.time()
        while time.time() - start < duration:
            self._set_led_raw(1, 0, 0)
            self._buzz(True)
            await asyncio.sleep(0.3)
            self._set_led_raw(0, 0, 0)
            self._buzz(False)
            await asyncio.sleep(0.3)

    def _buzz(self, state: bool):
        """Active/désactive le buzzer actif 5V."""
        if self._GPIO:
            self._GPIO.output(BUZZER_PIN, self._GPIO.HIGH if state else self._GPIO.LOW)
        else:
            logger.debug(f"[SIM] Buzzer: {'ON' if state else 'OFF'}")

    async def beep(self, times: int = 1, duration: float = 0.1):
        """Émet `times` bips courts."""
        for _ in range(times):
            self._buzz(True)
            await asyncio.sleep(duration)
            self._buzz(False)
            await asyncio.sleep(0.1)

    # ── PWM helpers ───────────────────────────────────────────
    async def _set_esc_us(self, us: int):
        duty = self._us_to_duty(us)
        if self.esc_pwm:
            self.esc_pwm.ChangeDutyCycle(duty)
        else:
            logger.debug(f"[SIM] ESC {us}µs")

    async def _set_servo_us(self, us: int):
        duty = self._us_to_duty(us)
        if self.servo_pwm:
            self.servo_pwm.ChangeDutyCycle(duty)
        else:
            logger.debug(f"[SIM] Servo {us}µs")

    def _us_to_duty(self, us: int) -> float:
        """Microsecondes → duty cycle % pour 50 Hz."""
        return (us / 20_000) * 100

    async def get_status(self) -> Dict:
        return {
            "speed":          round(self._current_speed, 3),
            "rudder":         round(self._current_rudder, 3),
            "armed":          self._armed,
            "emergency_stop": self._emergency_stop,
            "esc_us":         int(ESC_MIN_US + self._current_speed * (ESC_MAX_US - ESC_MIN_US)),
        }

    def __del__(self):
        try:
            if self._GPIO:
                if self.esc_pwm:   self.esc_pwm.stop()
                if self.servo_pwm: self.servo_pwm.stop()
                self._GPIO.cleanup()
        except Exception:
            pass
