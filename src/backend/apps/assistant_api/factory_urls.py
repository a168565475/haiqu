from django.urls import path

from . import factory_oauth
from .factory_mcp import FactoryMcp

urlpatterns = [
    path('mcp/factory', FactoryMcp.as_view(), name='factory-mcp'),
    path('.well-known/oauth-protected-resource/mcp/factory', factory_oauth.protected_resource),
    path('.well-known/oauth-authorization-server/mcp/factory', factory_oauth.metadata),
    path('mcp/factory/oauth/register', factory_oauth.FactoryRegister.as_view()),
    path('mcp/factory/oauth/authorize', factory_oauth.authorize),
    path('mcp/factory/oauth/token', factory_oauth.FactoryExchangeView.as_view()),
]
