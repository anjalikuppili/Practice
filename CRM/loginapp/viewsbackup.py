from django.shortcuts import render, redirect
from django.contrib.auth import login, authenticate,logout
from django.contrib.auth.decorators import login_required
from .forms import  CustomAuthenticationForm
from .models import Token
from django.http import JsonResponse
from django.utils.timezone import now, timedelta
from django.utils import timezone
import uuid
from dashboard_base.models import UserLoginHistory
from add_employee.models import Employee
from django.conf import settings
import base64 
from PIL import Image, ImageFile
from django.contrib import messages
import face_recognition, numpy as np, os, base64, io, uuid


def create_or_refresh_token(user):
    Token.objects.filter(user=user).delete()
    
    # Create a new token
    token = Token.objects.create(
        user=user,
        token=str(uuid.uuid4()),
        expires_at=now() + timedelta(hours=10)  # Token expires in 1 hour
    )
    return token

def refresh_token_view(request):
    token_value = request.session.get('auth_token')
    if token_value:
        try:
            token = Token.objects.get(token=token_value)
            
            if token.is_expired():
                # Generate a new token and set it in session
                new_token = create_or_refresh_token(token.user)  # You can create a function for this
                request.session['auth_token'] = str(new_token.token)
                return JsonResponse({'message': 'Token refreshed', 'new_token': str(new_token.token)})
            else:
                return JsonResponse({'message': 'Token is still valid', 'token': str(token.token)})
        except Token.DoesNotExist:
            return JsonResponse({'error': 'Invalid token'}, status=401)
    
    return JsonResponse({'error': 'No token found'}, status=400)
    

# Handle truncated images
ImageFile.LOAD_TRUNCATED_IMAGES = True
#base64-binary as text 
def base64_to_rgb_uint8(base64_str):
    header, encoded = base64_str.split(",", 1)
    image_bytes = base64.b64decode(encoded)
    pil_img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    #converts PIL - numpy array(bcoz face_recognition expects array)
    arr = np.ascontiguousarray(np.array(pil_img, dtype=np.uint8, order='C'))
    return arr

def get_face_encoding(img_array):
    encodings = face_recognition.face_encodings(img_array)
    print("Found encodings:", len(encodings))
    if not encodings:
        gray = np.ascontiguousarray(Image.fromarray(img_array).convert("L"), dtype=np.uint8)
        encodings = face_recognition.face_encodings(gray)
    if not encodings:
        raise ValueError("No face detected in image")
    return encodings[0]


# Logout view with face capture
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
        history.logout_time = now()
        history.save()

    Token.objects.filter(user=request.user).delete()
    request.session.pop('auth_token', None)

    logout(request)
    messages.success(request, "You have been logged out successfully.")
    return redirect("login")



# Login View 
def login_view(request):
    form = CustomAuthenticationForm(request, data=request.POST or None)

    if request.method == "POST" and form.is_valid():
        email = form.cleaned_data['username']
        password = form.cleaned_data['password']
        captured_image = request.POST.get("captured_image")

        user = authenticate(request, username=email, password=password)
        if not user:
            messages.error(request, "Invalid credentials.")
            return redirect('login')

        try:
            employee = Employee.objects.get(email=email)
        except Employee.DoesNotExist:
            messages.error(request, "Employee not found.")
            return redirect('login')

        # Require captured face
        if not captured_image:
            messages.error(request, "Please capture your face before login.")
            return redirect('login')

        try:
            pil_img = Image.open(io.BytesIO(base64.b64decode(captured_image.split(",", 1)[1]))).convert("RGB")
            pil_img = pil_img.resize((300, 300))
            img_array = np.ascontiguousarray(np.array(pil_img, dtype=np.uint8, order='C'))
            print("Captured image dtype:", img_array.dtype, "shape:", img_array.shape)

            captured_encoding = get_face_encoding(img_array)

            # Load stored encoding
            if employee.face_encoding:
                stored_encoding = np.array(employee.face_encoding)
            elif employee.image and os.path.exists(employee.image.path):
                stored_pil = Image.open(employee.image.path).convert("RGB").resize((300, 300))
                stored_arr = np.ascontiguousarray(np.array(stored_pil, dtype=np.uint8, order='C'))
                stored_encoding = get_face_encoding(stored_arr)
            else:
                messages.info(request, "Please register your face before continuing.")
                login(request, user)
                return redirect("face_register")

            # Compare both
            distance = face_recognition.face_distance([stored_encoding], captured_encoding)[0]
            if distance >= 0.5:  
                messages.error(request, "Face does not match stored image.")
                return redirect('login')

        except Exception as e:
            messages.error(request, f"Face verification failed: {e}")
            return redirect('login')

        login(request, user)
        UserLoginHistory.objects.create(user=user, login_time=now())
        token = create_or_refresh_token(user)
        request.session['auth_token'] = str(token.token)

        if user.role == 'admin':
            return redirect('admin_dashboard')
        elif user.role == 'employee':
            return redirect('employee_dashboard')
        else:
            return redirect('manager_dashboard')

    return render(request, 'login/login.html', {'form': form})

@login_required
def face_register(request):
    employee = Employee.objects.get(email=request.user.email)

    if request.method == "POST":
        captured_image = request.POST.get("captured_image")

        if not captured_image:
            messages.error(request, "Please capture an image first.")
            return redirect("face_register")

        try:
            # Decode and resize captured image
            pil_img = Image.open(io.BytesIO(base64.b64decode(captured_image.split(",", 1)[1]))).convert("RGB")
            pil_img = pil_img.resize((300, 300))
            img_array = np.ascontiguousarray(np.array(pil_img, dtype=np.uint8, order='C'))

            captured_encoding = get_face_encoding(img_array)

            # duplicates check
            for emp in Employee.objects.exclude(email=employee.email):
                if emp.face_encoding:
                    stored_enc = np.array(emp.face_encoding)
                elif emp.image and os.path.exists(emp.image.path):
                    stored_pil = Image.open(emp.image.path).convert("RGB").resize((300, 300))
                    stored_arr = np.ascontiguousarray(np.array(stored_pil, dtype=np.uint8, order='C'))
                    stored_enc = get_face_encoding(stored_arr)
                else:
                    continue

                distance = face_recognition.face_distance([stored_enc], captured_encoding)[0]
                if distance < 0.45:  #  tolerance
                    messages.error(request, f"This face already belongs to {emp.email}")
                    return redirect("face_register")

            # Save face image and encoding
            folder = os.path.join(settings.MEDIA_ROOT, "employee_faces")
            os.makedirs(folder, exist_ok=True)
            img_name = f"{employee.email}_face.jpg"
            img_path = os.path.join(folder, img_name)
            pil_img.save(img_path)

            employee.image = f"employee_faces/{img_name}"
            employee.face_encoding = captured_encoding.tolist()  
            employee.save()

            messages.success(request, "Face registered successfully!")
            return redirect("employee_dashboard")

        except Exception as e:
            messages.error(request, f"Face registration failed: {e}")
            return redirect("face_register")

    return render(request, "login/register.html")





















































from django.shortcuts import render, redirect
from django.contrib.auth import login, authenticate,logout
from django.contrib.auth.decorators import login_required
from .forms import  CustomAuthenticationForm
from .models import Token
from django.http import JsonResponse
from django.utils.timezone import now, timedelta
from django.utils import timezone
import uuid
from dashboard_base.models import UserLoginHistory
from add_employee.models import Employee
from django.conf import settings
import base64 
from PIL import Image, ImageFile
from django.contrib import messages
import face_recognition, numpy as np, os, base64, io, uuid


def create_or_refresh_token(user):
    Token.objects.filter(user=user).delete()
    
    # Create a new token
    token = Token.objects.create(
        user=user,
        token=str(uuid.uuid4()),
        expires_at=now() + timedelta(hours=10)  # Token expires in 1 hour
    )
    return token

def refresh_token_view(request):
    token_value = request.session.get('auth_token')
    if token_value:
        try:
            token = Token.objects.get(token=token_value)
            
            if token.is_expired():
                # Generate a new token and set it in session
                new_token = create_or_refresh_token(token.user)  # You can create a function for this
                request.session['auth_token'] = str(new_token.token)
                return JsonResponse({'message': 'Token refreshed', 'new_token': str(new_token.token)})
            else:
                return JsonResponse({'message': 'Token is still valid', 'token': str(token.token)})
        except Token.DoesNotExist:
            return JsonResponse({'error': 'Invalid token'}, status=401)
    
    return JsonResponse({'error': 'No token found'}, status=400)
    

# Handle truncated images
ImageFile.LOAD_TRUNCATED_IMAGES = True
#base64-binary as text 
def base64_to_rgb_uint8(base64_str):
    header, encoded = base64_str.split(",", 1)
    image_bytes = base64.b64decode(encoded)
    pil_img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    #converts PIL - numpy array(bcoz face_recognition expects array)
    arr = np.ascontiguousarray(np.array(pil_img, dtype=np.uint8, order='C'))
    return arr

def get_face_encoding(img_array):
    encodings = face_recognition.face_encodings(img_array)
    print("Found encodings:", len(encodings))
    if not encodings:
        gray = np.ascontiguousarray(Image.fromarray(img_array).convert("L"), dtype=np.uint8)
        encodings = face_recognition.face_encodings(gray)
    if not encodings:
        raise ValueError("No face detected in image")
    return encodings[0]


# Logout view with face capture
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
        history.logout_time = now()
        history.save()

    Token.objects.filter(user=request.user).delete()
    request.session.pop('auth_token', None)

    logout(request)
    messages.success(request, "You have been logged out successfully.")
    return redirect("login")



# Login View 
def login_view(request):
    form = CustomAuthenticationForm(request, data=request.POST or None)

    if request.method == "POST" and form.is_valid():
        email = form.cleaned_data['username']
        password = form.cleaned_data['password']
        captured_image = request.POST.get("captured_image")

        user = authenticate(request, username=email, password=password)
        if not user:
            messages.error(request, "Invalid credentials.")
            return redirect('login')

        try:
            employee = Employee.objects.get(email=email)
        except Employee.DoesNotExist:
            messages.error(request, "Employee not found.")
            return redirect('login')

        # Require captured face
        if not captured_image:
            messages.error(request, "Please capture your face before login.")
            return redirect('login')

        try:
            pil_img = Image.open(io.BytesIO(base64.b64decode(captured_image.split(",", 1)[1]))).convert("RGB")
            pil_img = pil_img.resize((300, 300))
            img_array = np.ascontiguousarray(np.array(pil_img, dtype=np.uint8, order='C'))
            print("Captured image dtype:", img_array.dtype, "shape:", img_array.shape)

            captured_encoding = get_face_encoding(img_array)

            # Load stored encoding
            # Validate if profile picture exists before comparing faces
            if not employee.image or not os.path.exists(employee.image.path):
                messages.error(request, "No registered face image found. Please register your face first to enable login.")
                return redirect('face_register')

            # Try to load stored encoding from DB or from saved image
            if employee.face_encoding:
                stored_encoding = np.array(employee.face_encoding)
            else:
                try:
                    stored_pil = Image.open(employee.image.path).convert("RGB").resize((300, 300))
                    stored_arr = np.ascontiguousarray(np.array(stored_pil, dtype=np.uint8, order='C'))
                    stored_encoding = get_face_encoding(stored_arr)

                    # Optional — auto-save the encoding if missing
                    employee.face_encoding = stored_encoding.tolist()
                    employee.save()
                except Exception as e:
                    messages.error(request, f"Could not process stored profile image. Please re-register your face. ({e})")
                    return redirect('face_register')

            # Compare both
            #distance = face_recognition.face_distance([stored_encoding], captured_encoding)[0]
            #if distance >= 0.5:  
                #messages.error(request, "Face does not match stored image.")
                #return redirect('login')
            # --- DEBUG INFO ---
            print("\n--- FACE VALIDATION DEBUG ---")
            print("Employee:", employee.email)
            print("Has stored image:", bool(employee.image))
            print("Has stored encoding in DB:", bool(employee.face_encoding))
            print("Stored encoding length:", len(stored_encoding))
            print("Captured encoding length:", len(captured_encoding))

            # Compare both encodings
            matches = face_recognition.compare_faces([stored_encoding], captured_encoding)
            distance = face_recognition.face_distance([stored_encoding], captured_encoding)[0]
            is_match = distance < 0.5
            print(f"Face match (custom rule): {is_match}")
            print(f"Face distance value: {distance}")


            if not matches[0] or distance >= 0.5:
                messages.error(request, "Face mismatch detected ")
                return redirect('login')

        except Exception as e:
            messages.error(request, f"Face verification failed: {e}")
            return redirect('login')

        login(request, user)
        UserLoginHistory.objects.create(user=user, login_time=now())
        token = create_or_refresh_token(user)
        request.session['auth_token'] = str(token.token)

        if user.role == 'admin':
            return redirect('admin_dashboard')
        elif user.role == 'employee':
            return redirect('employee_dashboard')
        else:
            return redirect('manager_dashboard')

    return render(request, 'login/login.html', {'form': form})

@login_required
def face_register(request):
    employee = Employee.objects.get(email=request.user.email)

    if request.method == "POST":
        captured_image = request.POST.get("captured_image")

        if not captured_image:
            messages.error(request, "Please capture an image first.")
            return redirect("face_register")

        try:
            # Decode and resize captured image
            pil_img = Image.open(io.BytesIO(base64.b64decode(captured_image.split(",", 1)[1]))).convert("RGB")
          
            pil_img = pil_img.resize((300, 300)).convert("RGB")

            img_array = np.ascontiguousarray(np.array(pil_img, dtype=np.uint8, order='C'))

            captured_encoding = get_face_encoding(img_array)

            # duplicates check
            for emp in Employee.objects.exclude(email=employee.email):
                if emp.face_encoding:
                    stored_enc = np.array(emp.face_encoding)
                elif emp.image and os.path.exists(emp.image.path):
                    stored_pil = Image.open(emp.image.path).convert("RGB").resize((300, 300))
                    stored_arr = np.ascontiguousarray(np.array(stored_pil, dtype=np.uint8, order='C'))
                    stored_enc = get_face_encoding(stored_arr)
                else:
                    continue

                distance = face_recognition.face_distance([stored_enc], captured_encoding)[0]
                if distance < 0.4:  #  tolerance
                    messages.error(request, f"This face already belongs to {emp.email}")
                    return redirect("face_register")

            # Save face image and encoding
            folder = os.path.join(settings.MEDIA_ROOT, "employee_faces")
            os.makedirs(folder, exist_ok=True)
            img_name = f"{employee.email}_face.jpg"
            img_path = os.path.join(folder, img_name)
            pil_img.save(img_path)

            employee.image = f"employee_faces/{img_name}"
            employee.face_encoding = captured_encoding.tolist()  
            employee.save()

            messages.success(request, "Face registered successfully!")
            return redirect("employee_dashboard")

        except Exception as e:
            messages.error(request, f"Face registration failed: {e}")
            return redirect("face_register")

    return render(request, "login/register.html")
