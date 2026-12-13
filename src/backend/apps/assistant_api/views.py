import logging

from django.conf import settings
from django.core.cache import caches
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle
from rest_framework.views import APIView

from apps.access_control.sales_policy import access_for
from apps.access_control.module_policy import has_permission
from apps.outsourcing.tube_selectors import CREATE_PERMISSION
from .authentication import FactoryBearerAuthentication
from .brief import daily_brief
from .models import ACT, PLAN_CREATE, READ
from .orders import ConfirmInput, PlanInput, confirm, preview

logger = logging.getLogger('assistant_api.access')


class FactoryThrottle(SimpleRateThrottle):
    def get_rate(self):
        return settings.ASSISTANT_RATE

    def get_cache_key(self, request, view):
        return f'assistant:ip:{request.META.get("REMOTE_ADDR", "unknown")}'

    @property
    def cache(self):
        return caches['configuration']


class EmployeeThrottle(FactoryThrottle):
    def get_cache_key(self, request, view):
        return f'assistant:employee:{request.employee.pk}'


class FactoryView(APIView):
    authentication_classes = [FactoryBearerAuthentication]
    permission_classes = [IsAuthenticated]
    renderer_classes = [JSONRenderer]
    throttle_classes = [EmployeeThrottle]
    required_scope = READ

    def perform_authentication(self, request):
        throttle = FactoryThrottle()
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
        logger.info('endpoint=%s employee=%s method=%s status=%s request_id=%s', type(self).__name__,
            getattr(getattr(request, 'employee', None), 'pk', None), request.method, response.status_code,
            getattr(request, 'request_id', None))
        return response

    def envelope(self, data, *, warnings=(), links=None, status=200):
        return Response({'generated_at': timezone.now(), 'timezone': timezone.get_current_timezone_name(),
            'data': data, 'warnings': list(warnings), 'links': links or {}}, status=status)


class MeView(FactoryView):
    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request):
        access = access_for(request)
        permissions = ('production_tasks.view_productiontask', 'production_scheduling.view_productionschedule',
            'material_issues.view_materialissue', 'workshop_reporting.view_workreport', 'outsourcing.view_outsourcingorder',
            CREATE_PERMISSION, PLAN_CREATE, 'attendance.view_attendance', 'samples.review_sample_application')
        scopes = {}
        for code in permissions:
            grant = access['actions'].get(code, {})
            scopes[code] = {'allowed': has_permission(request, code), 'scopes': grant.get('scopes', []),
                'resources': [s for s in grant.get('sources', []) if s.get('resource_ids')]}
        return self.envelope({'employee': request.employee.display_name, 'role': request.auth.role.role_code,
            'roles': access['roles'], 'scopes': request.auth.scopes, 'data_range': scopes})


class BriefView(FactoryView):
    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request):
        data, warnings, links = daily_brief(request)
        return self.envelope(data, warnings=warnings, links=links)


class PreviewView(FactoryView):
    required_scope = ACT

    @extend_schema(request=PlanInput, responses=OpenApiTypes.OBJECT)
    def post(self, request):
        order = PlanInput(data=request.data)
        order.is_valid(raise_exception=True)
        return self.envelope(preview(request, order.validated_data))


class CreateView(FactoryView):
    required_scope = ACT

    @extend_schema(request=ConfirmInput, parameters=[OpenApiParameter('Idempotency-Key', str,
        OpenApiParameter.HEADER, required=True)], responses={200: OpenApiTypes.OBJECT, 201: OpenApiTypes.OBJECT})
    def post(self, request):
        key = serializers.CharField(max_length=128, allow_blank=False).run_validation(request.headers.get('Idempotency-Key'))
        form = ConfirmInput(data=request.data)
        form.is_valid(raise_exception=True)
        order, created = confirm(request, form.validated_data, key)
        return self.envelope({'order_number': order.public_order_number, 'created': created, 'is_plan': True},
            links={'order': f'/workshop/outsourcing/tube/{order.pk}'}, status=201 if created else 200)
