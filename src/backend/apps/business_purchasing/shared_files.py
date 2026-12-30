"""给钉钉审批单看盖章合同用的网址：不用登录就能打开，所以每张图一个猜不出来的地址，也只有盖章合同能这样看。

订单删了、这张图去掉了，地址就打不开了。
"""
from pathlib import Path

from django.http import FileResponse
from django.utils.crypto import constant_time_compare, salted_hmac
from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView

from .files import file_path
from .models import AttachmentUse, BizOrderAttachment
from .permissions import BusinessPurchasingEnabled


def _signature(attachment_id):
    return salted_hmac("business_purchasing.signed_contract", str(attachment_id), algorithm="sha256").hexdigest()[:40]


def shared_url(attachment, origin):
    extension = Path(attachment.file.original_name).suffix.lower() or ".jpg"
    return f"{origin}/api/v1/business-purchasing/shared/{attachment.pk}-{_signature(attachment.pk)}{extension}"


class SharedContractView(APIView):
    authentication_classes = ()
    permission_classes = [BusinessPurchasingEnabled, AllowAny]

    @extend_schema(exclude=True)
    def get(self, request, pk, signature, extension):
        attachment = BizOrderAttachment.objects.select_related("file").filter(pk=pk, use=AttachmentUse.SIGNED).first()
        path = attachment and constant_time_compare(signature, _signature(pk)) and file_path(attachment.file)
        if not path:
            raise NotFound()
        response = FileResponse(path.open("rb"), content_type=attachment.file.content_type)
        response["Cache-Control"] = "private, max-age=3600"
        response["X-Content-Type-Options"] = "nosniff"
        response["X-Robots-Tag"] = "noindex, nofollow"
        return response
