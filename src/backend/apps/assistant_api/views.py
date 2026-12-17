import logging

from django.conf import settings
from django.core.cache import caches
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle
from rest_framework.views import APIView

from .authentication import JournalBearerAuthentication

logger = logging.getLogger('assistant_api.access')


class AssistantThrottle(SimpleRateThrottle):
    def get_rate(self):
        return settings.ASSISTANT_RATE

    def get_cache_key(self, request, view):
        return f'assistant:ip:{request.META.get("REMOTE_ADDR", "unknown")}'

    @property
    def cache(self):
        return caches['configuration']


class EmployeeThrottle(AssistantThrottle):
    def get_cache_key(self, request, view):
        return f'assistant:employee:{request.employee.pk}'


class JournalBaseView(APIView):
    authentication_classes = [JournalBearerAuthentication]
    permission_classes = [IsAuthenticated]
    renderer_classes = [JSONRenderer]
    throttle_classes = [EmployeeThrottle]
    required_scope = None

    def perform_authentication(self, request):
        throttle = AssistantThrottle()
        if not throttle.allow_request(request, self):
            self.throttled(request, throttle.wait())
        super().perform_authentication(request)

    def check_permissions(self, request):
        super().check_permissions(request)
        if self.required_scope not in request.auth.scopes:
            raise PermissionDenied('当前 Token 未开放此操作。')

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response['Cache-Control'] = 'no-store'
        logger.info('endpoint=%s employee=%s method=%s status=%s request_id=%s', request.path,
            getattr(getattr(request, 'employee', None), 'pk', None), request.method, response.status_code,
            getattr(request, 'request_id', None))
        return response

    def envelope(self, data, *, warnings=(), links=None, status=200):
        return Response({'generated_at': timezone.now(), 'timezone': timezone.get_current_timezone_name(),
            'data': data, 'warnings': list(warnings), 'links': links or {}}, status=status)
