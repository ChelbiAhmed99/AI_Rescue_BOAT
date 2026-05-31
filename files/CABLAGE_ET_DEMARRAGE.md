# 🚤 Guide Câblage & Démarrage — Bateau Autonome

## ══════════════════════════════════════════
## ÉTAPE 1 — ALIMENTATION (AVANT TOUT CÂBLAGE)
## ══════════════════════════════════════════

### ⚠️ IMPORTANT: NE JAMAIS CONNECTER LA LIPO AVANT D'AVOIR TOUT CÂBLÉ

### 1.1 — Régler le LM2596 AVANT de le connecter au RPi
1. Connecter uniquement: LiPo(+) → IN(+) LM2596, LiPo(−) → IN(−) LM2596
2. Mesurer à la sortie OUT(+)/OUT(−) avec un multimètre
3. Tourner le potentiomètre jusqu'à obtenir **5.10V exactement**
4. DÉCONNECTER la LiPo
5. Connecter ensuite: OUT(+) → Pin 2 RPi (5V), OUT(−) → Pin 6 RPi (GND)

```
LiPo (+) ──────────────── IN(+)  [LM2596]  OUT(+) ──── Pin 2 RPi (5V)
LiPo (-) ──────────────── IN(-)  [LM2596]  OUT(-) ──── Pin 6 RPi (GND)
```

---

## ══════════════════════════════════════════
## ÉTAPE 2 — GND COMMUN (BUS DE MASSE)
## ══════════════════════════════════════════

**TOUS les GND doivent être reliés ensemble.**
Créer un bus GND avec une breadboard ou des fils joints:

```
LiPo (−)
    │
    ├──── LM2596 IN(−)
    ├──── ESC GND (fil noir)
    ├──── RPi GND (Pin 6, 9, 14, 20...)
    ├──── MPU-6050 GND
    ├──── GPS NEO-6M GND
    ├──── MCP3008 DGND + AGND
    ├──── RGB LED (cathode commune)
    ├──── Buzzer (−)
    └──── Servo GND (fil marron/noir)
```

---

## ══════════════════════════════════════════
## ÉTAPE 3 — ESC 30A + MOTEUR BRUSHLESS
## ══════════════════════════════════════════

```
LiPo (+) ─────────────── ESC fil ROUGE (alimentation puissance)
LiPo (-) ─────────────── ESC fil NOIR  (alimentation puissance)

ESC → Moteur 2212:
  ESC Borne A ──── Moteur fil 1
  ESC Borne B ──── Moteur fil 2
  ESC Borne C ──── Moteur fil 3
  (Si sens inversé: échanger 2 fils entre eux)

ESC Signal (connecteur 3 pins):
  Signal (orange/blanc) ──── GPIO 18  (RPi Pin 12)
  5V BEC (rouge)         ──── NE PAS CONNECTER (LM2596 suffit)
  GND   (marron/noir)    ──── GND commun (RPi Pin 14)
```

**+ Hélice 70mm 2-Blade**: visser sur l'axe moteur avec l'écrou de blocage.

---

## ══════════════════════════════════════════
## ÉTAPE 4 — SERVO MG996R (GOUVERNAIL)
## ══════════════════════════════════════════

```
Servo MG996R (connecteur 3 fils):
  Signal (orange/jaune) ──── GPIO 19  (RPi Pin 35)
  VCC    (rouge)         ──── 5V      (RPi Pin 2 ou BEC ESC)
  GND    (marron/noir)   ──── GND commun

Note: Le MG996R consomme ~1A en charge. Si RPi instable,
      alimenter le servo depuis le BEC de l'ESC (5V/2A).
```

---

## ══════════════════════════════════════════
## ÉTAPE 5 — GPS NEO-6M (UART)
## ══════════════════════════════════════════

```
GPS NEO-6M:
  VCC ──── 3.3V   (RPi Pin 1)
  GND ──── GND commun
  TX  ──── GPIO 15 / RX  (RPi Pin 10)  ← GPS envoie, RPi reçoit
  RX  ──── GPIO 14 / TX  (RPi Pin 8)   ← optionnel (config GPS)

⚠️  Le NEO-6M peut fonctionner en 3.3V ou 5V.
    Ici on utilise 3.3V pour la compatibilité RPi.
```

**Activer UART sur RPi:**
```bash
sudo raspi-config
# Interface Options → Serial Port
# "Login shell over serial?" → NO
# "Serial port hardware enabled?" → YES
# Reboot
```

Vérifier: `ls /dev/serial0` → doit pointer vers ttyAMA0

---

## ══════════════════════════════════════════
## ÉTAPE 6 — IMU MPU-6050 (I2C)
## ══════════════════════════════════════════

```
MPU-6050:
  VCC ──── 3.3V   (RPi Pin 1)
  GND ──── GND commun
  SDA ──── GPIO 2 (RPi Pin 3)
  SCL ──── GPIO 3 (RPi Pin 5)
  AD0 ──── GND    (adresse I2C 0x68)

⚠️  NE PAS connecter VCC au 5V! Le MPU-6050 est en 3.3V.
    Certains modules ont un régulateur intégré (vérifier).
```

**Activer I2C sur RPi:**
```bash
sudo raspi-config
# Interface Options → I2C → YES
# Reboot
```

Vérifier: `sudo i2cdetect -y 1`
→ Doit afficher **0x68** dans le tableau

---

## ══════════════════════════════════════════
## ÉTAPE 7 — MCP3008 ADC (SPI) + DIVISEUR TENSION
## ══════════════════════════════════════════

### 7.1 — Câblage MCP3008

```
MCP3008 (vue de dessus, encoche en haut):

  CH0 (Pin 1)  ──── Nœud diviseur tension  ← mesure batterie
  CH1..CH7     ──── (non utilisés, laisser libres)
  DGND (Pin 9) ──── GND commun
  CS   (Pin 10)──── GPIO 8 / CE0  (RPi Pin 24)
  DIN  (Pin 11)──── GPIO 10/ MOSI (RPi Pin 19)
  DOUT (Pin 12)──── GPIO 9 / MISO (RPi Pin 21)
  CLK  (Pin 13)──── GPIO 11/ SCLK (RPi Pin 23)
  AGND (Pin 14)──── GND commun
  VREF (Pin 15)──── 3.3V (RPi Pin 17)
  VDD  (Pin 16)──── 3.3V (RPi Pin 17)
```

### 7.2 — Diviseur de tension (OBLIGATOIRE)

La LiPo 3S peut atteindre 12.6V. Le MCP3008 supporte max 3.3V en entrée.
Il faut réduire la tension avec 2 résistances:

```
LiPo (+) ────── R1 (10 kΩ) ────┬──── GND
                                │
                           MCP3008 CH0 (Pin 1)
                                │
                           R2 (3.3 kΩ) ──── GND
```

Calcul: V_CH0 = V_bat × R2/(R1+R2) = V_bat × 3.3/13.3
→ 12.6V × 0.248 = **3.13V** (< 3.3V ✓)

**Activer SPI sur RPi:**
```bash
sudo raspi-config
# Interface Options → SPI → YES
# Reboot
```

Vérifier: `ls /dev/spidev0.*` → doit afficher spidev0.0

---

## ══════════════════════════════════════════
## ÉTAPE 8 — RGB LED MODULE
## ══════════════════════════════════════════

### Pour LED à cathode commune (GND commun):

```
RGB LED Module (cathode commune):
  GND (cathode) ──── GND commun

  R (anode rouge) ──── R (220 Ω) ──── GPIO 20 (RPi Pin 38)
  G (anode vert)  ──── R (220 Ω) ──── GPIO 21 (RPi Pin 40)
  B (anode bleu)  ──── R (220 Ω) ──── GPIO 16 (RPi Pin 36)
```

### Pour LED à anode commune (+):

```
  VCC (anode commune) ──── 3.3V (RPi Pin 1)

  R (cathode rouge) ──── R (220 Ω) ──── GPIO 20
  G (cathode vert)  ──── R (220 Ω) ──── GPIO 21
  B (cathode bleu)  ──── R (220 Ω) ──── GPIO 16
```

⚠️ Modifier dans motor_controller.py si anode commune:
```python
GPIO.output(pin, GPIO.LOW if active else GPIO.HIGH)  # Logique inversée
```

---

## ══════════════════════════════════════════
## ÉTAPE 9 — BUZZER ACTIF 5V
## ══════════════════════════════════════════

```
Buzzer actif 5V:
  (+) ──── R (1 kΩ) ──── GPIO 17 (RPi Pin 11)
  (−) ──── GND commun

Note: La résistance 1kΩ protège le GPIO (max 16mA).
      Un buzzer actif génère son son seul quand HIGH.
      Ne pas confondre avec un buzzer passif.
```

---

## ══════════════════════════════════════════
## ÉTAPE 10 — CAMÉRA PI CAMERA MODULE (CSI)
## ══════════════════════════════════════════

```
Pi Camera Module:
  Câble ruban ──── Port CSI du Raspberry Pi
  (Soulever le verrou, insérer le câble côté contacts vers HDMI,
   rabaisser le verrou)

Activer dans raspi-config:
  sudo raspi-config → Interface Options → Camera → YES
  (ou: Legacy Camera sur RPi OS Bullseye+)
```

---

## ══════════════════════════════════════════
## RÉCAPITULATIF PIN-OUT COMPLET RPi 4
## ══════════════════════════════════════════

```
RPi 4 GPIO Header (40 pins):

Pin  1 [3.3V ] ──── VCC: GPS, MPU-6050, MCP3008 VDD+VREF
Pin  2 [5V   ] ──── LM2596 OUT(+), Servo VCC
Pin  3 [GPIO2] ──── MPU-6050 SDA
Pin  5 [GPIO3] ──── MPU-6050 SCL
Pin  6 [GND  ] ──── GND commun (un des nombreux GND)
Pin  8 [GPIO14TX] ─ GPS RX (optionnel)
Pin 10 [GPIO15RX] ─ GPS TX → RPi reçoit NMEA
Pin 11 [GPIO17] ─── Buzzer actif (+) via 1kΩ
Pin 12 [GPIO18] ─── ESC signal (PWM 50Hz)
Pin 19 [MOSI  ] ─── MCP3008 DIN (Pin 11)
Pin 21 [MISO  ] ─── MCP3008 DOUT (Pin 12)
Pin 23 [SCLK  ] ─── MCP3008 CLK (Pin 13)
Pin 24 [CE0   ] ─── MCP3008 CS (Pin 10)
Pin 35 [GPIO19] ─── Servo MG996R signal (PWM 50Hz)
Pin 36 [GPIO16] ─── RGB LED Bleu (via 220Ω)
Pin 38 [GPIO20] ─── RGB LED Rouge (via 220Ω)
Pin 40 [GPIO21] ─── RGB LED Vert (via 220Ω)
```

---

## ══════════════════════════════════════════
## ÉTAPE 11 — INSTALLATION LOGICIELLE
## ══════════════════════════════════════════

```bash
# 1. Mettre à jour
sudo apt update && sudo apt upgrade -y

# 2. Dépendances système
sudo apt install -y python3 python3-pip python3-venv \
  libopencv-dev python3-opencv git i2c-tools

# 3. Créer dossiers
sudo mkdir -p /opt/bateau /var/log/bateau
sudo chown pi:pi /opt/bateau /var/log/bateau

# 4. Copier les fichiers du projet
cp *.py /opt/bateau/
cp requirements.txt /opt/bateau/
cp index.html /opt/bateau/

# 5. Environnement Python
cd /opt/bateau
python3 -m venv venv
source venv/bin/activate

# 6. Installer dépendances
pip install --upgrade pip
pip install -r requirements.txt

# 7. Modèle YOLO
python3 -c "from ultralytics import YOLO; YOLO('yolov8n.pt')"
```

---

## ══════════════════════════════════════════
## ÉTAPE 12 — TESTS MATÉRIEL (AVANT MISE À L'EAU)
## ══════════════════════════════════════════

```bash
# Test I2C (MPU-6050 doit afficher 0x68)
sudo i2cdetect -y 1

# Test SPI (MCP3008)
ls /dev/spidev*

# Test UART (GPS)
cat /dev/serial0
# Doit afficher des trames NMEA: $GPRMC,...

# Test GPIO (LEDs + Buzzer)
python3 -c "
import RPi.GPIO as GPIO, time
GPIO.setmode(GPIO.BCM)
for pin in [17, 20, 21, 16]:
    GPIO.setup(pin, GPIO.OUT)
    GPIO.output(pin, True)
    time.sleep(0.2)
    GPIO.output(pin, False)
GPIO.cleanup()
print('GPIO OK')
"

# Test ESC (ATTENTION: sans hélice!)
# Connecter l'ESC, il doit émettre des bips d'armement au démarrage
python3 -c "
import RPi.GPIO as GPIO, time
GPIO.setmode(GPIO.BCM)
GPIO.setup(18, GPIO.OUT)
pwm = GPIO.PWM(18, 50)
pwm.start(5.0)  # 1000µs = arrêt
time.sleep(3)
pwm.stop()
GPIO.cleanup()
print('ESC test OK - vous avez entendu les bips?')
"
```

---

## ══════════════════════════════════════════
## ÉTAPE 13 — LANCEMENT DU SYSTÈME
## ══════════════════════════════════════════

```bash
# Activer l'environnement
source /opt/bateau/venv/bin/activate
cd /opt/bateau

# Lancer
python3 main.py

# Logs en temps réel (autre terminal)
tail -f /var/log/bateau/system.log
```

### Séquence de démarrage attendue:
1. 🔴 LED rouge allumée brièvement
2. ESC émet 2-3 bips (armement)
3. 🟢 LED verte allumée = système prêt
4. 3 bips courts du buzzer = startup OK
5. GPS commence à chercher le fix (2-3 min en extérieur)

---

## ══════════════════════════════════════════
## ÉTAPE 14 — APPLICATION MOBILE
## ══════════════════════════════════════════

1. Trouver l'IP du RPi: `hostname -I`
2. Ouvrir `index.html` dans un navigateur
3. Modifier l'URL WebSocket dans le fichier:
   ```javascript
   const WS_URL = 'ws://192.168.X.X:8765';  // IP de votre RPi
   ```
4. Même réseau WiFi que le bateau

---

## ══════════════════════════════════════════
## DÉPANNAGE RAPIDE
## ══════════════════════════════════════════

| Symptôme | Vérification |
|----------|-------------|
| RPi ne démarre pas | Vérifier LM2596 réglé à 5.1V |
| ESC pas de bip | Vérifier alimentation LiPo + câble signal GPIO18 |
| 0x68 absent (i2cdetect) | Vérifier SDA→Pin3, SCL→Pin5, VCC→3.3V (pas 5V!) |
| GPS pas de trames | Vérifier TX GPS → Pin 10 RPi, UART activé |
| MCP3008 erreur lecture | Vérifier SPI activé, CH0 via diviseur tension |
| LED ne s'allume pas | Vérifier résistances 220Ω, cathode/anode commune |
| Buzzer silencieux | Vérifier résistance 1kΩ, buzzer ACTIF (pas passif) |
| Tension batterie = 0V | Vérifier diviseur tension R1/R2 et connexion CH0 |
```
