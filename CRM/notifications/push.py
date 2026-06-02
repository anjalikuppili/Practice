from firebase_admin import messaging
from .models import DeviceToken


def send_push_to_users(users, title, body, data_payload=None):
    tokens = list(
        DeviceToken.objects.filter(user__in=users)
        .values_list("token", flat=True)
    )

    print("🔔 [FCM] Triggered")
    print(f"👤 Users count: {len(users)}")
    print(f"📱 Tokens found: {len(tokens)}")

    if not tokens:
        print("⚠️ [FCM] No tokens found → skipping push")
        return {"success": False, "msg": "No tokens found"}

    message = messaging.MulticastMessage(
        data={
            "title": str(title),
            "body": str(body),
            **(data_payload or {})
        },
        tokens=tokens,
    )

    try:
        print("🚀 [FCM] Sending multicast message...")

        response = messaging.send_each_for_multicast(message)

        print(f"✅ [FCM] Success: {response.success_count}")
        print(f"❌ [FCM] Failures: {response.failure_count}")

        if response.failure_count > 0:
            invalid_tokens = [
                tokens[i]
                for i, resp in enumerate(response.responses)
                if not resp.success
            ]

            if invalid_tokens:
                print(f"🧹 [FCM] Removing invalid tokens: {invalid_tokens}")
                DeviceToken.objects.filter(token__in=invalid_tokens).delete()

        return {
            "success": True,
            "success_count": response.success_count,
            "failure_count": response.failure_count,
        }

    except Exception as e:
        print(f"🔥 [FCM ERROR] {str(e)}")
        return {"success": False, "error": str(e)}