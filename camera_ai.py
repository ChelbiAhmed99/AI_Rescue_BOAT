#!/usr/bin/env python3
"""
Module de Détection IA - Caméra + YOLO
=======================================
Détecte les victimes en détresse dans l'eau
en utilisant YOLOv8 avec un modèle personnalisé.
"""

import asyncio
import base64
import logging
import time
from typing import List, Dict, Tuple, Optional

import cv2
import numpy as np

logger = logging.getLogger('CameraAI')


class CameraAI:
    """Détection de victimes par IA sur Raspberry Pi 4."""

    MODEL_PATH = '/opt/bateau/models/victim_detection.pt'
    CONFIDENCE_THRESHOLD = 0.60
    NMS_THRESHOLD = 0.45
    INPUT_SIZE = (640, 640)

    def __init__(self):
        self.model = None
        self.camera = None
        self.frame_count = 0
        self.detection_count = 0
        self._last_frame_time = 0

    async def initialize(self):
        """Initialise la caméra et charge le modèle YOLO."""
        logger.info("Initialisation de la caméra et du modèle IA...")

        # Charger YOLOv8 (Ultralytics)
        try:
            from ultralytics import YOLO
            self.model = YOLO(self.MODEL_PATH)
            logger.info(f"Modèle YOLO chargé: {self.MODEL_PATH}")
        except Exception as e:
            logger.warning(f"Modèle personnalisé non trouvé, utilisation YOLO nano: {e}")
            from ultralytics import YOLO
            self.model = YOLO('yolov8n.pt')

        # Initialiser la caméra (CSI ou USB)
        self.camera = await self._init_camera()
        logger.info("Caméra initialisée avec succès.")

    async def _init_camera(self):
        """Initialise la caméra Raspberry Pi CSI ou USB."""
        # Essai caméra CSI (GStreamer pipeline)
        csi_pipeline = (
            "libcamerasrc ! video/x-raw,width=1280,height=720,framerate=30/1 ! "
            "videoconvert ! video/x-raw,format=BGR ! appsink drop=1"
        )
        cap = cv2.VideoCapture(csi_pipeline, cv2.CAP_GSTREAMER)
        if cap.isOpened():
            logger.info("Caméra CSI ouverte.")
            return cap

        # Fallback USB
        for idx in range(3):
            cap = cv2.VideoCapture(idx)
            if cap.isOpened():
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
                cap.set(cv2.CAP_PROP_FPS, 30)
                logger.info(f"Caméra USB ouverte sur /dev/video{idx}")
                return cap

        raise RuntimeError("Aucune caméra détectée!")

    async def capture_frame(self) -> Optional[np.ndarray]:
        """Capture une image de la caméra."""
        if not self.camera:
            return None

        # Non-bloquant via executor
        loop = asyncio.get_event_loop()
        ret, frame = await loop.run_in_executor(None, self.camera.read)

        if not ret or frame is None:
            logger.warning("Échec de capture d'image.")
            return None

        self.frame_count += 1
        return frame

    async def detect_victims(self) -> Tuple[Optional[str], List[Dict]]:
        """
        Détecte les victimes dans le flux vidéo.
        
        Returns:
            Tuple[frame_base64, list_of_detections]
        """
        frame = await self.capture_frame()
        if frame is None:
            return None, []

        # Limiter à 10 FPS pour économiser le CPU
        now = time.time()
        if now - self._last_frame_time < 0.1:
            return None, []
        self._last_frame_time = now

        # Inférence YOLO (executor pour ne pas bloquer l'event loop)
        loop = asyncio.get_event_loop()
        results = await loop.run_in_executor(
            None, self._run_inference, frame
        )

        detections = self._parse_detections(results, frame)

        # Dessiner les boîtes de détection
        annotated_frame = self._annotate_frame(frame.copy(), detections)

        # Encoder en base64 pour transmission
        frame_b64 = self._encode_frame(annotated_frame)

        if detections:
            self.detection_count += 1

        return frame_b64, detections

    def _run_inference(self, frame: np.ndarray):
        """Exécute l'inférence YOLO (bloquant, dans executor)."""
        results = self.model(
            frame,
            conf=self.CONFIDENCE_THRESHOLD,
            iou=self.NMS_THRESHOLD,
            imgsz=self.INPUT_SIZE[0],
            verbose=False,
            device='cpu',  # Raspberry Pi: CPU
        )
        return results

    def _parse_detections(self, results, frame: np.ndarray) -> List[Dict]:
        """Parse les résultats YOLO en liste de détections."""
        detections = []
        h, w = frame.shape[:2]

        for result in results:
            boxes = result.boxes
            if boxes is None:
                continue

            for box in boxes:
                cls_id = int(box.cls[0])
                confidence = float(box.conf[0])
                
                # Classes à détecter: 0=person (COCO), ou classes personnalisées
                if cls_id not in [0]:  # Adapter selon le modèle
                    continue

                x1, y1, x2, y2 = box.xyxy[0].tolist()

                # Filtrer les détections hors de l'eau (partie basse de l'image)
                center_y = (y1 + y2) / 2 / h
                if center_y < 0.3:  # Ignorer le ciel
                    continue

                detections.append({
                    'class': 'victim',
                    'confidence': confidence,
                    'bbox': {
                        'x1': int(x1), 'y1': int(y1),
                        'x2': int(x2), 'y2': int(y2),
                        'cx': int((x1+x2)/2), 'cy': int((y1+y2)/2),
                    },
                    'area': (x2-x1) * (y2-y1),
                    'frame_size': {'w': w, 'h': h},
                })

        return detections

    def _annotate_frame(self, frame: np.ndarray, detections: List[Dict]) -> np.ndarray:
        """Dessine les annotations sur l'image."""
        for det in detections:
            bb = det['bbox']
            conf = det['confidence']
            
            # Couleur selon confiance (rouge = haute confiance)
            color = (0, int(255*(1-conf)), int(255*conf))
            
            # Boîte de détection
            cv2.rectangle(frame, (bb['x1'], bb['y1']), (bb['x2'], bb['y2']), color, 2)
            
            # Label
            label = f"VICTIME {conf:.0%}"
            label_size = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.6, 2)[0]
            cv2.rectangle(frame,
                (bb['x1'], bb['y1']-label_size[1]-8),
                (bb['x1']+label_size[0]+4, bb['y1']),
                color, -1)
            cv2.putText(frame, label, (bb['x1']+2, bb['y1']-4),
                cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255,255,255), 2)

        # Timestamp
        ts = time.strftime("%H:%M:%S")
        cv2.putText(frame, f"BATEAU SAUVETAGE | {ts} | Frames: {self.frame_count}",
            (10, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255,255,255), 1)

        return frame

    def _encode_frame(self, frame: np.ndarray, quality: int = 70) -> str:
        """Encode l'image en JPEG base64 pour transmission."""
        _, buffer = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, quality])
        return base64.b64encode(buffer).decode('utf-8')

    async def get_snapshot(self) -> Optional[str]:
        """Capture et retourne une image unique en base64."""
        frame = await self.capture_frame()
        if frame is None:
            return None
        return self._encode_frame(frame)

    async def shutdown(self):
        """Libère les ressources caméra."""
        if self.camera:
            self.camera.release()
            logger.info(f"Caméra libérée. {self.frame_count} frames capturées, "
                       f"{self.detection_count} détections.")
