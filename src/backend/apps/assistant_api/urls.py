from django.urls import path

from .views import BriefView, CreateView, MeView, PreviewView
from .manager_views import ManagerJournalsView
from .delivery_views import journal_token_page
from .factory_views import ActionItemsView, DeliveryRiskView, LightActionView, SectionView

from .write_actions import WriteView
from .write_catalog import OPERATIONS

urlpatterns = [
    path('manager/work-journals', ManagerJournalsView.as_view()),
    path('manager/work-journals/token', journal_token_page),
    path('me', MeView.as_view()),
    path('factory/daily-brief', BriefView.as_view()),
    path('outsourcing/tube-powder-coating/preview', PreviewView.as_view()),
    path('outsourcing/tube-powder-coating', CreateView.as_view()),
    path('factory/tasks/<uuid:pk>', SectionView.as_view(section='task-detail')),
    path('factory/delivery-risks', DeliveryRiskView.as_view()),
    path('factory/action-items', ActionItemsView.as_view()),
]

urlpatterns += [path(f'factory/{section}', SectionView.as_view(section=section))
                for section in ('overview', 'production-progress', 'material-shortages', 'outsourcing-status', 'workforce-today')]
urlpatterns += [path(f'factory/action-items/<uuid:pk>/{operation}', LightActionView.as_view(operation=operation))
                for operation in ('ack', 'snooze', 'assign')]


urlpatterns += [path(f'factory/operations/{operation}/<uuid:pk>', WriteView.as_view(operation=operation))
                for operation in OPERATIONS]
