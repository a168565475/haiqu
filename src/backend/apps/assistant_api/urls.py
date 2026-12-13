from django.urls import path

from .views import BriefView, CreateView, MeView, PreviewView

urlpatterns = [
    path('me', MeView.as_view()),
    path('factory/daily-brief', BriefView.as_view()),
    path('outsourcing/tube-powder-coating/preview', PreviewView.as_view()),
    path('outsourcing/tube-powder-coating', CreateView.as_view()),
]
