from django.urls import path
from .views import *
 
urlpatterns = [
    path('guest-home/', home, name='guest_home'), 
    path('pricing/', pricing, name='pricing'),
    path('signin/', signin, name='signin'),
    path('signup/', signup, name='signup'),
    path('customer_content/', customer_content, name='customer_content'),
    path('admin-content/', admin_content, name='admin_content'),
    path('crm_showcase/', show_case, name='show_case'),
]