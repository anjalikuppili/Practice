"""
URL configuration for the pylearn_module app.

Mount this in your root urls.py:

    path("learn/python/", include("pylearn_module.urls", namespace="pylearn")),

All URLs are prefixed with  /learn/python/
"""

from django.urls import path
from . import views

app_name = "pylearn"

urlpatterns = [
    # /learn/python/
    path("", views.first_lesson_redirect, name="home"),

    # /learn/python/<slug>/
    path("<slug:slug>/", views.lesson_view, name="lesson"),

    # /learn/python/<slug>/complete/  — lightweight JSON mark-complete
    path("<slug:slug>/complete/", views.mark_complete_api, name="mark_complete"),
]
