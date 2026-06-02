from django.urls import path
from . import views

urlpatterns = [
    path('inout-data/', views.inout_punch_data, name='inout_data'),
    path('admin-inout-data/',views.inout_punch_data,name='InoutData'),
 
]
