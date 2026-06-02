from django.shortcuts import render, redirect
from django.contrib.auth import login, authenticate,logout
from django.contrib.auth.decorators import login_required
from .forms import  CustomAuthenticationForm
from .models import Token
from django.http import JsonResponse
from django.utils.timezone import now, timedelta
from django.utils import timezone
from dashboard_base.models import UserLoginHistory
from add_employee.models import Employee
from django.conf import settings
from PIL import Image, ImageFile 
from django.contrib import messages
import numpy as np, os, base64, io, uuid
from django.urls import reverse
from loginapp.utils import create_or_refresh_token
from django.views.decorators.http import require_POST
from datetime import timedelta

from loginapp.websocket_control import broadcast_global_logout
 

# Handle truncated images
ImageFile.LOAD_TRUNCATED_IMAGES = True
#base64-binary as text
def base64_to_rgb_uint8(base64_str):
    header, encoded = base64_str.split(",", 1)
    image_bytes = base64.b64decode(encoded)
    pil_img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    #converts PIL - numpy array(bcoz face_recognition expects array)
    arr = np.ascontiguousarray(np.array(pil_img, dtype=np.uint8))
    return arr
 
def get_single_face_encoding(img_array):
    import face_recognition
    face_locations = face_recognition.face_locations(img_array)
    
    #  No face
    if len(face_locations) == 0:
        raise ValueError("No face detected. Please position your face properly.")

    #  Multiple faces
    if len(face_locations) > 1:
        raise ValueError("Multiple faces detected. Only one person is allowed.")

    #  Exactly one face
    encodings = face_recognition.face_encodings(img_array, face_locations)
    return encodings[0]

 
# Logout view 
@login_required
def logout_view(request):
    # Save captured face if provided
    if request.method == "POST":
        captured_image = request.POST.get("captured_image")
        if captured_image:
            try:
                employee = Employee.objects.get(email=request.user.email)
                img_name = f"{request.user.email}_face_logout.jpg"
                img_path = os.path.join(settings.MEDIA_ROOT, "employee_faces", img_name)
                os.makedirs(os.path.dirname(img_path), exist_ok=True)
                pil_img = Image.open(io.BytesIO(base64.b64decode(captured_image.split(",",1)[1]))).convert("RGB")
                pil_img.save(img_path)
            except Exception as e:
                print(f"Face processing failed on logout: {e}")
 
    # Updating logout time
    history = UserLoginHistory.objects.filter(user=request.user, logout_time__isnull=True).last()
    if history:
        reason = request.GET.get("reason", "manual")
        history.logout_time = now()
        history.logout_reason = reason
        history.save()
 
 
    Token.objects.filter(user=request.user).delete()
    request.session.pop('auth_token', None)

    # Cleanup FCM token for the current session/browser
    fcm_token = request.session.get("fcm_token")
    if fcm_token:
        try:
            from notifications.models import DeviceToken
            DeviceToken.objects.filter(token=fcm_token, user=request.user).delete()
        except Exception as e:
            print(f"FCM token cleanup failed on logout: {e}")
            
    logout(request)
    return redirect(f"/login/?reason={reason}")
 
def login_view(request):
    import face_recognition
    form = CustomAuthenticationForm(request, data=request.POST or None)

    if request.method == "POST":
        if form.is_valid():
            email = form.cleaned_data['username'].strip().lower()
            password = form.cleaned_data['password']
            captured_image = request.POST.get("captured_image")

            # Authenticate user
            import time

            start = time.time()
            user = authenticate(request, username=email, password=password)
            time.sleep(max(0, 0.3 - (time.time() - start)))
            if not user:
                messages.error(request, "Invalid credentials. Please check your email or password.")
                return render(request, 'login/login.html', {'form': form})

            # Get Employee record
            try:
                employee = Employee.objects.get(email=email)
            except Employee.DoesNotExist:
                messages.error(request, "Employee not found.")
                return render(request, 'login/login.html', {'form': form})

            # -----------------------------------------
            # FACE LOGIN BYPASS CHECK
            # -----------------------------------------
            FACE_BYPASS = getattr(settings, "FACE_LOGIN_BYPASS_EMAILS", set())

            if email not in FACE_BYPASS:

                # Face capture required
                if not captured_image:
                    messages.error(request, "Please capture your face before login.")
                    return render(request, 'login/login.html', {'form': form})

                # Check stored image
                if not employee.image or not os.path.exists(employee.image.path):
                    messages.error(request, "No profile image found.")
                    return render(request, 'login/login.html', {'form': form})

                # Face verification
                try:
                    captured_array = base64_to_rgb_uint8(captured_image)
                    captured_encoding = get_single_face_encoding(captured_array)

                    stored_pil = Image.open(employee.image.path).convert("RGB")
                    stored_array = np.ascontiguousarray(np.array(stored_pil, dtype=np.uint8))
                    stored_encoding = get_single_face_encoding(stored_array)

                    matches = face_recognition.compare_faces(
                        [stored_encoding],
                        captured_encoding,
                        tolerance=0.6
                    )

                    distance = face_recognition.face_distance(
                        [stored_encoding],
                        captured_encoding
                    )[0]

                    if not matches[0] or distance > 0.6:
                        messages.error(request, "Face mismatch detected.")
                        return render(request, 'login/login.html', {'form': form})

                except Exception as e:
                    messages.error(request, f"Face verification failed: {e}")
                    return render(request, 'login/login.html', {'form': form})

            else:
                print(f"Face verification skipped for: {email}")

            # -----------------------------------------
            # SUCCESS LOGIN
            # -----------------------------------------
            login(request, user)
            token = create_or_refresh_token(user)
            request.session['auth_token'] = str(token.token)

            # Role based redirect
            if user.role == 'admin':
                next_url = reverse('admin_dashboard')
            elif user.role == 'employee':
                next_url = reverse('employee_dashboard')
           
            elif user.role == 'trainee':
                next_url = reverse('trainee_dashboard')
            elif user.role == 'tele_caller':
                next_url = reverse('telecaller_dashboard')
            else:
                messages.warning(request, f"Unknown role '{user.role}'. Please contact admin.")
                next_url = reverse('login') 

            return render(request, 'login/home.html', {
                'user': user,
                'next_url': next_url
            })

        else:
            messages.error(request, "Invalid credentials. Please check your email or password.")
            return render(request, 'login/login.html', {'form': form})

    return render(request, 'login/login.html', {'form': form})

 
 
 


@require_POST
def update_activity(request):
    token_value = request.session.get("auth_token")

    if not token_value:
        return JsonResponse({"status": "no-token"}, status=401)

    token = (
        Token.objects
        .only("id", "expires_at", "last_seen_at")
        .filter(token=token_value)
        .first()
    )

    if not token:
        return JsonResponse({"status": "invalid"}, status=401)

    current_time = now()

    # ✅ ALWAYS update last_seen_at (this is the fix)
    token.last_seen_at = current_time

    # ✅ OPTIONAL: extend expiry only when needed (keep your optimization)
    if token.expires_at and (token.expires_at - current_time) < timedelta(hours=1):
        token.expires_at = current_time + timedelta(hours=10)
        token.save(update_fields=["last_seen_at", "expires_at"])
    else:
        token.save(update_fields=["last_seen_at"])

    return JsonResponse({"status": "ok"})
def logout_all_users(request):
    if request.method == "POST":
        Token.objects.all().delete()
        broadcast_global_logout()
        return render(request, "logout_success.html")

    return render(request, "force_logout.html")
