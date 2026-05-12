from django.urls import path
from . import views

app_name = 'reporting'

urlpatterns = [
    path('dashboard_reporting/', views.dashboard_reporting, name='dashboard_reporting'),
]