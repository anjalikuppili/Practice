# utils.py
from datetime import timedelta
from django.utils.timezone import now
from .models import Token
import uuid
from django.conf import settings
 
 
TOKEN_EXPIRY_TIME = timedelta(hours=8)

def create_or_refresh_token(user):
    token_value = str(uuid.uuid4())

    token, created = Token.objects.update_or_create(
        user=user,
        defaults={
            "token": token_value,
            "expires_at": now() + TOKEN_EXPIRY_TIME,
            "last_seen_at": now(),  
        }
    )
    return token 
 
import base64, io, numpy as np
from PIL import Image
import face_recognition
 
def base64_to_numpy(base64_str):
    header, encoded = base64_str.split(",", 1)
    img_bytes = base64.b64decode(encoded)
    pil_img = Image.open(io.BytesIO(img_bytes)).convert("RGB")
    return np.array(pil_img)
 
def get_face_vector(img_array):
    encodings = face_recognition.face_encodings(img_array)
    if not encodings:
        raise ValueError("No face detected")
    return encodings[0]   # this is the 128-d vector