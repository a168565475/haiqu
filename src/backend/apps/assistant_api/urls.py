from django.urls import path

from .views import BriefView, CreateView, MeView, PreviewView
from .manager_views import ManagerJournalsView
from .delivery_views import journal_token_page

urlpatterns = [
    path('manager/work-journals', ManagerJournalsView.as_view()),
    path('manager/work-journals/token', journal_token_page),
    path('me', MeView.as_view()),
    path('factory/daily-brief', BriefView.as_view()),
    path('outsourcing/tube-powder-coating/preview', PreviewView.as_view()),
    path('outsourcing/tube-powder-coating', CreateView.as_view()),
]
