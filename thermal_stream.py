# thermal_stream.py
import board
import busio
import adafruit_mlx90640
import numpy as np
import cv2
import threading
import time

class ThermalCamera:
    def __init__(self):
        self.i2c = busio.I2C(board.SCL, board.SDA, frequency=400000)
        self.mlx = adafruit_mlx90640.MLX90640(self.i2c)
        self.mlx.refresh_rate = adafruit_mlx90640.RefreshRate.REFRESH_8_HZ
        self.frame = [0]*768
        self.streaming = False  # flag to control stream
        self.lock = threading.Lock()

    def start(self):
        with self.lock:
            self.streaming = True

    def stop(self):
        with self.lock:
            self.streaming = False

    def get_frame(self):
        with self.lock:
            if not self.streaming:
                return None

        try:
            self.mlx.getFrame(self.frame)
            data = np.reshape(self.frame, (24, 32))
            # Normalize
            norm_data = np.uint8(255 * (data - np.min(data)) / (np.max(data) - np.min(data)))
            # Resize & apply color map
            heatmap = cv2.resize(norm_data, (640, 480), interpolation=cv2.INTER_CUBIC)
            heatmap = cv2.applyColorMap(heatmap, cv2.COLORMAP_JET)
            # Encode JPEG
            ret, jpeg = cv2.imencode('.jpg', heatmap)
            if ret:
                return jpeg.tobytes()
            return None
        except ValueError:
            return None
