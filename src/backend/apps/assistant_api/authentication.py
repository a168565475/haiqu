from django.db.models import F, Q
from django.views.decorators.debug import sensitive_variables
from drf_spectacular.extensions import OpenApiAuthenticationExtension
from rest_framework.authentication import BaseAuthentication, get_authorization_header
from rest_framework.exceptions import AuthenticationFailed

from apps.access_control.selectors import current_assignments
from .models import AssistantToken, MuseJournalGrant
from .oauth_serializers import JOURNAL_PATH
from .oauth_services import trusted_callbacks


class FactoryBearerAuthentication(BaseAuthentication):
    def authenticate_header(self, request):
        return 'Bearer'

    @sensitive_variables()
    def authenticate(self, request):
        parts = get_authorization_header(request).split()
        if len(parts) != 2 or parts[0].lower() != b'bearer' or len(parts[1]) != 64 or not parts[1].isascii():
            raise AuthenticationFailed('请提供有效的 Muse Token。')
        secret = parts[1].decode('ascii')
        token = AssistantToken.objects.select_related('employee__user', 'role').filter(
            Q(purpose=AssistantToken.FACTORY, digest=AssistantToken.hash_secret(secret)) |
            Q(purpose=AssistantToken.JOURNAL, digest=AssistantToken.hash_secret(secret, AssistantToken.JOURNAL),
              role__role_code='GENERAL_MANAGER'),
            revoked_at=None,
            employee__status='ACTIVE', employee__archived_at=None, employee__user__is_active=True,
        ).first()
        if token is None and request.method == 'GET' and request.path_info == JOURNAL_PATH:
            token = MuseJournalGrant.objects.select_related('employee__user', 'role', 'binding').filter(
                Q(binding__testing=False, binding__manager_employee_id=F('employee_id'),
                  binding__manager_user_id=F('user_id'), role__role_code='GENERAL_MANAGER') |
                Q(binding__testing=True, binding__test_employee_id=F('employee_id'),
                  binding__test_user_id=F('user_id'), user__is_staff=True, user__is_superuser=True),
                token_digest=MuseJournalGrant.hash_secret(secret), consumed_at__isnull=False, revoked_at=None,
                employee__status='ACTIVE', employee__archived_at=None, employee__user__is_active=True,
                employee__user_id=F('user_id'), binding__revoked_at=None,
                client__revoked_at=None, redirect_uri__in=trusted_callbacks(),
            ).first()
        if token is None or not current_assignments(token.employee).filter(role_profile_id=token.role_id).exists():
            raise AuthenticationFailed('Muse Token 或其员工角色已失效。')
        request.employee = token.employee
        return token.employee.user, token


class BearerSchema(OpenApiAuthenticationExtension):
    target_class = FactoryBearerAuthentication
    name = 'factoryBearer'

    def get_security_definition(self, auto_schema):
        return {'type': 'http', 'scheme': 'bearer'}
