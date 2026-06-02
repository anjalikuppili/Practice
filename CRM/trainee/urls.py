from django.urls import path
from . import views


urlpatterns = [

    path('trainee_dashboard/', views.trainee_dashboard, name='trainee_dashboard'),
    path('materials/', views.materials_list, name='materials_list'),
    path('materials/upload/', views.upload_material, name='upload_material'),

    

]