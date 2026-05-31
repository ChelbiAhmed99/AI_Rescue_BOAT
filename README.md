# 🚤 Bateau Autonome de Sauvetage

Système complet de bateau autonome de sauvetage basé sur Raspberry Pi 4,
avec détection IA des victimes, navigation GPS et application mobile de contrôle.

---

## 📁 Structure du Projet

```
bateau_sauvetage/
├── boat_system/              # Code Raspberry Pi
│   ├── main.py               # Point d'entrée principal
│   ├── camera_ai.py          # Détection victime YOLOv8
│   ├── motor_controller.py   # ESC + Servo (GPIO PWM)
│   ├── gps_imu.py            # GPS NMEA + IMU MPU-6050
│   ├── communication.py      # Serveur WebSocket
│   ├── solar_monitor.py      # MPPT + Alertes Audio
│   └── requirements.txt      # Dépendances Python
├── mobile_app/
│   └── index.html            # Application mobile (HTML/JS)
└── README.md
```

---

## ⚙️ Matériel Requis

| Composant              | Modèle                    | Interface    |
|------------------------|---------------------------|--------------|
| Ordinateur central     | Raspberry Pi 4 (4GB RAM)  | —            |
| Caméra                 | Pi Camera v2 / USB        | CSI / USB    |
| ESC moteur             | BLHeli-32 30A+            | GPIO PWM     |
| Moteur brushless       | 3536-900KV watercooled    | via ESC      |
| Servo gouvernail       | MG996R 180°               | GPIO PWM     |
| GPS                    | NEO-M8N UART              | UART /dev/ttyAMA0 |
| IMU                    | MPU-6050 / MPU-9250       | I2C          |
| Régulateur solaire     | Victron MPPT 75/15        | UART VE.Direct |
| Panneaux solaires      | 2× 50W 18V                | via MPPT     |
| Batterie               | LiFePO4 12V 20Ah          | —            |
| Module WiFi            | RTL8812AU USB / intégré   | USB / intégré|
| Haut-parleur           | 5W 8Ω mini                | Jack 3.5mm   |
| LEDs                   | Bande LED 12V             | GPIO         |
| Fusibles               | 20A + 5A                  | —            |

---

## 🚀 Étapes d'Installation et d'Exécution

### ÉTAPE 1 — Préparation du Raspberry Pi

```bash
# Mettre à jour le système
sudo apt update && sudo apt upgrade -y

# Installer les outils système nécessaires
sudo apt install -y \
  python3 python3-pip python3-venv \
  libopencv-dev python3-opencv \
  espeak-ng aplay \
  i2c-tools \
  gpsd gpsd-clients \
  git

# Activer les interfaces nécessaires
sudo raspi-config nonint do_i2c 0      # Activer I2C
sudo raspi-config nonint do_serial 2   # Activer UART
sudo raspi-config nonint do_camera 0   # Activer caméra CSI
```

### ÉTAPE 2 — Télécharger le Projet

```bash
# Créer le dossier du projet
mkdir -p /opt/bateau
cd /opt/bateau

# Copier les fichiers du projet (ou cloner depuis git)
# git clone https://github.com/votre-repo/bateau-sauvetage.git .

# Créer les dossiers nécessaires
mkdir -p /opt/bateau/models
mkdir -p /opt/bateau/sounds
mkdir -p /var/log/bateau
```

### ÉTAPE 3 — Environnement Python Virtuel

```bash
cd /opt/bateau/boat_system

# Créer l'environnement virtuel
python3 -m venv venv

# Activer l'environnement
source venv/bin/activate

# Installer les dépendances
pip install --upgrade pip
pip install -r requirements.txt
```

### ÉTAPE 4 — Télécharger le Modèle IA

```bash
# Option A: Modèle YOLOv8 standard (person detection)
cd /opt/bateau/models
python3 -c "from ultralytics import YOLO; YOLO('yolov8n.pt')"

# Option B: Placer votre modèle personnalisé ici
# cp votre_modele.pt /opt/bateau/models/victim_detection.pt
```

### ÉTAPE 5 — Configuration GPIO (Câblage)

```
Raspberry Pi 4 GPIO:
┌─────────────────────────────────────────┐
│ GPIO 18 (Pin 12) ──→ Signal ESC         │
│ GPIO 19 (Pin 35) ──→ Signal Servo       │
│ GPIO 20 (Pin 38) ──→ LED Verte          │
│ GPIO 21 (Pin 40) ──→ LED Rouge          │
│ SDA (Pin 3)      ──→ SDA MPU-6050      │
│ SCL (Pin 5)      ──→ SCL MPU-6050      │
│ GND              ──→ GND Commun         │
│ 5V (Pin 2)       ──→ 5V ESC BEC       │
└─────────────────────────────────────────┘
```

Vérifier la détection I2C:
```bash
i2cdetect -y 1
# Doit afficher 0x68 (MPU-6050)
```

### ÉTAPE 6 — Lancer le Système Bateau

```bash
# Activer l'environnement
source /opt/bateau/boat_system/venv/bin/activate

# Lancer le système principal
cd /opt/bateau/boat_system
python3 main.py
```

Logs en temps réel:
```bash
tail -f /var/log/bateau/system.log
```

### ÉTAPE 7 — Démarrage Automatique (Service Systemd)

```bash
# Créer le fichier de service
sudo nano /etc/systemd/system/bateau.service
```

Contenu du fichier service:
```ini
[Unit]
Description=Bateau Autonome de Sauvetage
After=network.target

[Service]
Type=simple
User=pi
WorkingDirectory=/opt/bateau/boat_system
ExecStart=/opt/bateau/boat_system/venv/bin/python3 main.py
Restart=on-failure
RestartSec=10
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
```

```bash
# Activer et démarrer le service
sudo systemctl daemon-reload
sudo systemctl enable bateau.service
sudo systemctl start bateau.service

# Vérifier le statut
sudo systemctl status bateau.service
```

### ÉTAPE 8 — Application Mobile

1. **Sur smartphone ou PC** : Ouvrir le fichier `mobile_app/index.html` dans un navigateur
2. **Modifier l'adresse IP** dans le fichier HTML :
   ```javascript
   const WS_URL = 'ws://192.168.1.100:8765'; // Remplacer par l'IP du Raspberry Pi
   ```
3. **Trouver l'IP du Raspberry Pi** :
   ```bash
   ip addr show wlan0 | grep "inet "
   # ou
   hostname -I
   ```
4. Ouvrir l'app sur le même réseau WiFi que le bateau

---

## 🧪 Tests Sans Matériel (Mode Simulation)

Tous les modules fonctionnent en mode simulation si le matériel n'est pas présent :

```bash
# Tester uniquement la détection IA (webcam PC)
python3 camera_ai.py

# Tester la communication WebSocket
python3 communication.py

# L'application mobile active automatiquement le mode démo
# si le bateau n'est pas connecté (simulation après 3 secondes)
```

---

## 📡 API WebSocket — Format des Messages

### Du bateau → Application Mobile

```json
// Télémétrie (toutes les secondes)
{"type":"telemetry","data":{"position":{"lat":36.82,"lon":10.18},"motors":{"speed":0.5},"solar":{"battery_voltage":12.6}}}

// Alerte victime détectée
{"type":"alert","data":{"type":"victim_detected","confidence":0.91,"frame_base64":"...","position":{...}}}
```

### Application Mobile → Bateau

```json
// Confirmer le sauvetage
{"type":"confirm_rescue"}

// Annuler la mission
{"type":"cancel_mission"}

// Retour à la base
{"type":"return_home","home_position":{"lat":36.82,"lon":10.18}}

// Contrôle manuel
{"type":"manual_control","speed":0.5,"rudder":-0.3}
```

---

## 🔧 Dépannage

| Problème                        | Solution                                        |
|---------------------------------|-------------------------------------------------|
| ESC ne répond pas               | Vérifier alimentation 5V BEC, re-armer l'ESC   |
| IMU non détecté (i2cdetect)     | Vérifier câblage SDA/SCL, activer I2C           |
| GPS pas de fix                  | Attendre 2-3 min en extérieur, antenne visible  |
| Caméra non détectée             | `sudo raspi-config` → Interface → Camera ON     |
| WebSocket refused               | Vérifier IP, pare-feu: `sudo ufw allow 8765`   |
| Modèle YOLO manquant            | `python3 -c "from ultralytics import YOLO; YOLO('yolov8n.pt')"` |

---

## 📊 Consommation Énergétique Estimée

| Composant          | Consommation |
|--------------------|-------------|
| Raspberry Pi 4     | 5–8W        |
| Moteur (croisière) | 60–100W     |
| Caméra + IA        | 2W          |
| GPS + IMU          | 0.5W        |
| LEDs               | 5W          |
| **Total**          | **~75–115W**|
| Panneaux (2×50W)   | 60–100W     |

---

*Projet Bateau Autonome de Sauvetage — Raspberry Pi 4 + YOLOv8*
