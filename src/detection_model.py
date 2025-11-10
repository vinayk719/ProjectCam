import tensorflow as tf
import numpy as np
import tensorflow_hub as hub
from .settings import CONFIG

class TFDetector:
    def __init__(self, model_url=None, input_size=(320, 320)):
        self.model_url = model_url or CONFIG['detection']['model']
        print("Loading model from:", self.model_url)
        # Using TF Hub model signature
        self.model = hub.load(self.model_url)
        self.input_size = input_size

    def preprocess(self, frame):
        # frame BGR (cv2) -> RGB
        img = frame[:, :, ::-1]
        img_resized = tf.image.resize(img, self.input_size)
        img_uint8 = tf.cast(img_resized, tf.uint8)
        return tf.expand_dims(img_uint8, 0)

    def detect(self, frame):
        # returns list of detections: [{'score':..., 'class':int, 'box':[...]}, ...]
        input_tensor = self.preprocess(frame)
        outputs = self.model(input_tensor)
        scores = outputs['detection_scores'][0].numpy()
        classes = outputs['detection_classes'][0].numpy().astype(int)
        boxes = outputs['detection_boxes'][0].numpy()
        detections = []
        for s, c, b in zip(scores, classes, boxes):
            detections.append({'score': float(s), 'class': int(c), 'box': b.tolist()})
        return detections