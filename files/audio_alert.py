#!/usr/bin/env python3
"""
Alertes Audio — Buzzer Actif 5V
=================================
Gère les alertes sonores via buzzer actif 5V sur GPIO.
Patterns de bips différents selon le type d'alerte.

GPIO:
  GPIO 17 (Pin 11) → Buzzer actif 5V (fil +)
  GND    (Pin 9)   → Buzzer (fil -)

Note: Le buzzer ACTIF génère le son lui-même quand HIGH.
      Ne pas confondre avec buzzer PASSIF (nécessite PWM).
"""

import asyncio
import logging

logger = logging.getLogger('AudioAlert')

BUZZER_PIN = 17  # GPIO 17

# Patterns de bips: liste de (durée_ON, durée_OFF) en secondes
PATTERNS = {
    'startup':        [(0.1, 0.05)] * 3,                         # 3 bips courts
    'victim_alert':   [(0.5, 0.2)] * 5,                          # 5 bips longs
    'arrival':        [(0.1, 0.05), (0.1, 0.05), (0.5, 0.0)],   # 2 courts + 1 long
    'mission_start':  [(0.2, 0.1)] * 2,                          # 2 bips moyens
    'mission_cancel': [(0.8, 0.0)],                               # 1 bip long
    'low_battery':    [(0.1, 0.1)] * 6,                          # 6 bips rapides
    'emergency':      [(0.3, 0.1)] * 10,                         # 10 bips urgence
}


class AudioAlert:
    """Alertes sonores via buzzer actif 5V sur GPIO 17."""

    def __init__(self):
        self._GPIO       = None
        self._simulation = False
        self._buzzing    = False

    async def initialize(self):
        """Initialise le pin GPIO du buzzer."""
        try:
            import RPi.GPIO as GPIO
            self._GPIO = GPIO
            GPIO.setmode(GPIO.BCM)
            GPIO.setwarnings(False)
            GPIO.setup(BUZZER_PIN, GPIO.OUT)
            GPIO.output(BUZZER_PIN, GPIO.LOW)
            logger.info(f"Buzzer actif 5V initialisé sur GPIO {BUZZER_PIN}.")
        except ImportError:
            logger.warning("RPi.GPIO absent — Mode simulation buzzer.")
            self._simulation = True

    def _buzz_set(self, state: bool):
        """Active ou coupe le buzzer."""
        if self._GPIO:
            self._GPIO.output(BUZZER_PIN, self._GPIO.HIGH if state else self._GPIO.LOW)
        else:
            logger.debug(f"[SIM] Buzzer {'BZZZ' if state else '----'}")

    async def _play_pattern(self, pattern_key: str):
        """Joue un pattern de bips."""
        pattern = PATTERNS.get(pattern_key, [(0.1, 0.1)])
        for on_time, off_time in pattern:
            self._buzz_set(True)
            await asyncio.sleep(on_time)
            self._buzz_set(False)
            if off_time > 0:
                await asyncio.sleep(off_time)

    async def play_startup_sound(self):
        await self._play_pattern('startup')

    async def play_victim_alert(self):
        """Bips d'alerte victime (tâche arrière-plan)."""
        logger.info("ALERTE VICTIME — Buzzer activé!")
        asyncio.create_task(self._play_pattern('victim_alert'))

    async def play_arrival_sound(self):
        await self._play_pattern('arrival')

    async def play_mission_start(self):
        await self._play_pattern('mission_start')

    async def play_mission_cancel(self):
        await self._play_pattern('mission_cancel')

    async def play_low_battery(self):
        await self._play_pattern('low_battery')

    async def announce_tts(self, text: str):
        """
        Synthèse vocale via espeak-ng (si connecté à un haut-parleur ou
        sortie HDMI). Sinon, un bip de confirmation suffit.
        """
        try:
            proc = await asyncio.create_subprocess_exec(
                'espeak-ng', '-v', 'fr', '-s', '140', text,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            await proc.wait()
            logger.info(f"TTS: {text}")
        except Exception:
            # Pas de TTS disponible → bip de confirmation
            await self._play_pattern('startup')
            logger.debug(f"TTS indisponible, bip joué pour: {text}")
