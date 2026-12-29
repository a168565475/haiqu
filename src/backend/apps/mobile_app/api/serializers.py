from rest_framework import serializers


class WorkbenchEntrySerializer(serializers.Serializer):
    key = serializers.CharField()
    title = serializers.CharField()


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
