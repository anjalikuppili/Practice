import firebase_admin
from firebase_admin import credentials, messaging
import os

#service account key path
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
cred_path = os.path.join(BASE_DIR, "firebase_key.json")

# Initialize Firebase only once
if not firebase_admin._apps:
    cred = credentials.Certificate(cred_path)
    firebase_admin.initialize_app(cred)

#Send a push notification to a specific device token
def send_push_notification(token, title, body):
    message = messaging.Message(
        data={
            "title": str(title),
            "body": str(body),
        },
        token=token,
    )
    try:
        response = messaging.send(message)                                                              # Send the notification
        print("Successfully sent message:", response)
        return response
    except Exception as e:
        print(f"Error sending push notification: {e}")
        from .models import DeviceToken
        DeviceToken.objects.filter(token=token).delete()
        return None
