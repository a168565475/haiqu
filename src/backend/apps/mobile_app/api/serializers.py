from rest_framework import serializers

from ..models import AppDevice


class WorkbenchEntrySerializer(serializers.Serializer):
    key = serializers.CharField()
    title = serializers.CharField()
    scope = serializers.CharField(required=False, help_text="warehouse：没有查看权限，取列表和详情要带 warehouse_stage=all；照常取的没有这一项")


class WorkbenchGroupSerializer(serializers.Serializer):
    key = serializers.CharField()
    title = serializers.CharField()
    entries = WorkbenchEntrySerializer(many=True)


class AppProfileSerializer(serializers.Serializer):
    display_name = serializers.CharField()
    role_titles = serializers.ListField(child=serializers.CharField())


class AppConfigSerializer(serializers.Serializer):
    min_version = serializers.CharField()
    latest_version = serializers.CharField()
    download_url = serializers.CharField(allow_blank=True)
    # 下面三项登录后才有
    assistant = serializers.BooleanField(required=False)
    workbench = WorkbenchGroupSerializer(many=True, required=False)
    profile = AppProfileSerializer(required=False)


class AppConfigResponseSerializer(serializers.Serializer):
    data = AppConfigSerializer()


class DeviceRegistrationSerializer(serializers.ModelSerializer):
    class Meta:
        model = AppDevice
        fields = ["device_id", "platform", "model", "app_version", "push_token"]


class RegisteredDeviceSerializer(serializers.Serializer):
    device_id = serializers.CharField()
    session_expires_at = serializers.DateTimeField()


class RegisteredDeviceResponseSerializer(serializers.Serializer):
    data = RegisteredDeviceSerializer()


class PasswordChangeSerializer(serializers.Serializer):
    current_password = serializers.CharField(max_length=128, trim_whitespace=False, write_only=True)
    new_password = serializers.CharField(max_length=128, trim_whitespace=False, write_only=True)


class TodoBoardRowSerializer(serializers.Serializer):
    title = serializers.CharField()
    value = serializers.IntegerField()
    target = serializers.DictField(allow_null=True)


class TodoRowSerializer(serializers.Serializer):
    title = serializers.CharField()
    soft = serializers.CharField(allow_blank=True, help_text="title 后面浅色的字")
    tail = serializers.CharField(allow_blank=True, help_text="再后面的话")
    number = serializers.CharField(allow_blank=True)
    sub = serializers.CharField(allow_blank=True)
    side = serializers.CharField(allow_blank=True)
    tone = serializers.CharField(allow_blank=True, help_text="danger、action 或空")
    target = serializers.DictField(allow_null=True)


class TodoSectionSerializer(serializers.Serializer):
    key = serializers.CharField()
    title = serializers.CharField()
    count = serializers.IntegerField()
    state = serializers.CharField(help_text="ok 或 not_scanned")
    rows = TodoRowSerializer(many=True)
    more = serializers.BooleanField()


class TodoSerializer(serializers.Serializer):
    board = TodoBoardRowSerializer(many=True)
    sections = TodoSectionSerializer(many=True)
    badges = serializers.DictField(child=serializers.IntegerField())


class TodoResponseSerializer(serializers.Serializer):
    data = TodoSerializer()
