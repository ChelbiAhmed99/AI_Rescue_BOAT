#!/usr/bin/env python3
"""
Moniteur Solaire (MPPT) + Alertes Audio
=========================================
Surveille le régulateur solaire MPPT et
gère les alertes sonores du bateau.
"""

import asyncio
import logging
import time
from typing import Dict

logger = logging.getLogger('SolarAudio')


# ============================================================
# MONITEUR SOLAIRE MPPT
# ============================================================

class SolarMonitor:
    """
    Lit les données du régulateur solaire MPPT via UART/Modbus.
    Compatible avec Victron MPPT ou régulateurs Modbus génériques.
    """

    MPPT_UART_PORT  = '/dev/ttyUSB0'
    MPPT_BAUDRATE   = 19200

    def __init__(self):
        self._serial = None
        self._last_data = {
            'panel_voltage': 18.0,
            'panel_power': 50.0,
            'battery_voltage': 12.6,
            'battery_current': 2.5,
            'charge_state': 'bulk',
            'daily_energy_wh': 0.0,
        }
        self._simulation = True

    async def initialize(self):
        """Initialise la connexion au régulateur MPPT."""
        try:
            import serial
            self._serial = serial.Serial(
                self.MPPT_UART_PORT,
                self.MPPT_BAUDRATE,
                timeout=1.0
            )
            self._simulation = False
            logger.info(f"Régulateur MPPT connecté sur {self.MPPT_UART_PORT}")
        except Exception as e:
            logger.warning(f"MPPT non disponible (simulation): {e}")
            self._simulation = True

        # Démarrer la lecture en arrière-plan
        asyncio.create_task(self._mppt_reader_loop())

    async def _mppt_reader_loop(self):
        """Lit les données MPPT en continu."""
        while True:
            try:
                if self._simulation:
                    self._simulate_solar()
                else:
                    await self._read_victron_ve_direct()
                await asyncio.sleep(5.0)
            except Exception as e:
                logger.debug(f"Erreur lecture MPPT: {e}")
                await asyncio.sleep(10.0)

    async def _read_victron_ve_direct(self):
        """Lit le protocole VE.Direct de Victron."""
        loop = asyncio.get_event_loop()
        
        def read_ve_direct():
            data = {}
            if not self._serial:
                return data
            self._serial.flushInput()
            timeout = time.time() + 2.0
            while time.time() < timeout:
                line = self._serial.readline().decode('ascii', errors='ignore').strip()
                if '\t' in line:
                    key, value = line.split('\t', 1)
                    data[key] = value
            return data

        raw = await loop.run_in_executor(None, read_ve_direct)
        
        # Mapping VE.Direct
        if 'V' in raw:
            self._last_data['battery_voltage'] = int(raw['V']) / 1000.0
        if 'I' in raw:
            self._last_data['battery_current'] = int(raw['I']) / 1000.0
        if 'VPV' in raw:
            self._last_data['panel_voltage'] = int(raw['VPV']) / 1000.0
        if 'PPV' in raw:
            self._last_data['panel_power'] = float(raw['PPV'])
        if 'H20' in raw:
            self._last_data['daily_energy_wh'] = int(raw['H20']) * 10.0
        if 'CS' in raw:
            states = {'0':'off', '2':'fault', '3':'bulk', '4':'absorption', '5':'float'}
            self._last_data['charge_state'] = states.get(raw['CS'], 'unknown')

    def _simulate_solar(self):
        """Simule les données solaires."""
        import math
        hour = time.localtime().tm_hour + time.localtime().tm_min / 60.0
        sun_factor = max(0, math.sin(math.pi * (hour - 6) / 12)) if 6 <= hour <= 18 else 0
        
        self._last_data = {
            'panel_voltage': 18.0 + sun_factor * 3.0,
            'panel_power': sun_factor * 80.0,
            'battery_voltage': 12.2 + sun_factor * 0.6,
            'battery_current': sun_factor * 4.0 - 1.5,
            'charge_state': 'bulk' if sun_factor > 0.3 else 'float',
            'daily_energy_wh': sun_factor * 400.0,
        }

    async def get_status(self) -> Dict:
        """Retourne les données actuelles du système solaire."""
        return {**self._last_data}


# ============================================================
# ALERTES AUDIO
# ============================================================

class AudioAlert:
    """
    Gère les alertes sonores du bateau.
    Utilise aplay/pygame pour la sirène et le haut-parleur.
    """

    SOUNDS = {
        'startup':      '/opt/bateau/sounds/startup.wav',
        'victim_alert': '/opt/bateau/sounds/victim_alert.wav',
        'arrival':      '/opt/bateau/sounds/arrival.wav',
        'mission_start':'/opt/bateau/sounds/mission_start.wav',
        'mission_cancel':'/opt/bateau/sounds/mission_cancel.wav',
        'low_battery':  '/opt/bateau/sounds/low_battery.wav',
        'siren_short':  '/opt/bateau/sounds/siren_short.wav',
    }

    def __init__(self):
        self._mixer_initialized = False
        self._siren_active = False

    async def initialize(self):
        """Initialise le système audio."""
        try:
            import pygame.mixer
            pygame.mixer.init(frequency=44100, size=-16, channels=1, buffer=512)
            self._mixer_initialized = True
            logger.info("Système audio initialisé (pygame.mixer).")
        except Exception as e:
            logger.warning(f"Audio pygame non disponible: {e}")
            self._mixer_initialized = False

    async def play_sound(self, sound_key: str):
        """Joue un son prédéfini."""
        sound_path = self.SOUNDS.get(sound_key)
        if not sound_path:
            logger.warning(f"Son inconnu: {sound_key}")
            return

        try:
            if self._mixer_initialized:
                import pygame.mixer
                sound = pygame.mixer.Sound(sound_path)
                sound.play()
                logger.info(f"Son joué: {sound_key}")
            else:
                # Fallback aplay (ALSA Linux)
                loop = asyncio.get_event_loop()
                proc = await asyncio.create_subprocess_exec(
                    'aplay', '-q', sound_path,
                    stdout=asyncio.subprocess.DEVNULL,
                    stderr=asyncio.subprocess.DEVNULL,
                )
                await proc.wait()
        except Exception as e:
            logger.warning(f"Erreur lecture son {sound_key}: {e}")

    async def play_startup_sound(self):
        await self.play_sound('startup')

    async def play_victim_alert(self):
        """Alerte haute priorité: sirène répétée."""
        logger.info("ALERTE VICTIME - Sirène activée!")
        self._siren_active = True
        asyncio.create_task(self._siren_loop())

    async def _siren_loop(self, cycles: int = 5):
        """Joue la sirène en boucle."""
        for _ in range(cycles):
            if not self._siren_active:
                break
            await self.play_sound('siren_short')
            await asyncio.sleep(1.5)
        self._siren_active = False

    async def play_arrival_sound(self):
        self._siren_active = False  # Couper sirène
        await self.play_sound('arrival')

    async def play_mission_start(self):
        await self.play_sound('mission_start')

    async def play_mission_cancel(self):
        self._siren_active = False
        await self.play_sound('mission_cancel')

    async def announce_tts(self, text: str):
        """
        Synthèse vocale via espeak (pour annonces vocales).
        Ex: "Victime détectée, mission de sauvetage en cours"
        """
        try:
            proc = await asyncio.create_subprocess_exec(
                'espeak-ng', '-v', 'fr', '-s', '140', text,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            await proc.wait()
        except Exception as e:
            logger.warning(f"TTS espeak non disponible: {e}")
