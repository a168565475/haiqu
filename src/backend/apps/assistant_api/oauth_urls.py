from django.urls import path

from . import oauth_views

urlpatterns = [
    path("oauth/authorize", oauth_views.authorize),
    path("oauth/register", oauth_views.RegisterView.as_view()),
    path("oauth/token", oauth_views.TokenView.as_view()),
    path(".well-known/oauth-authorization-server", oauth_views.metadata),
]
