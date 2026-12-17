"""厂长只读生产分析。周期按 ERP 本地日历计算，所有查询禁止写库或取号。"""
from calendar import monthrange
from datetime import timedelta

from django.conf import settings
from django.db import connection
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError

from . import inspection
from .factory_sections import available
from .orders import StrictInput
from .write_actions import preview_query, validated


class PageInput(StrictInput):
    task_number = serializers.CharField(max_length=50, default='')
    page = serializers.IntegerField(min_value=1, max_value=100000, default=1)

    def validate_task_number(self, value):
        return value.upper()


class OutsourcingInput(PageInput):
    start_date = serializers.DateField(required=False)
    end_date = serializers.DateField(required=False)


class ReviewInput(StrictInput):
    date = serializers.DateField(required=False)


def enabled(request):
    return settings.FACTORY_ANALYSIS_ENABLED and inspection.enabled(request)


def period(action, today, anchor):
    if anchor and anchor > today:
        raise ValidationError('不能复盘未来日期。')
    if action == 'weekly-review':
        anchor = anchor or today - timedelta(days=today.weekday() + 1)
        start = anchor - timedelta(days=anchor.weekday())
        last = start + timedelta(days=6)
    else:
        anchor = anchor or today.replace(day=1) - timedelta(days=1)
        start = anchor.replace(day=1)
        last = start.replace(day=monthrange(start.year, start.month)[1])
    return start, min(last, today), last >= today


def _read(request, action, args, now, warnings):
    today = now.date()
    if action in ('weekly-review', 'monthly-review'):
        from .analysis_review import review
        params = validated(ReviewInput, args)
        start, end, partial = period(action, today, params.get('date'))
        if partial:
            warnings.append('当前周期尚未结束，数据只统计至本次查询时。')
        return review(request, start, end, now, warnings)
    if action == 'outsourcing-performance':
        from .analysis_outsourcing import outsourcing_performance
        params = validated(OutsourcingInput, args)
        if ('start_date' in params) != ('end_date' in params):
            raise ValidationError('开始和结束日期须一起提供。')
        start = params.pop('start_date', today - timedelta(days=29))
        end = params.pop('end_date', today)
        if start > end or end > today or (end - start).days >= 366:
            raise ValidationError('日期须按先后顺序填写，截止日不能晚于今日，最多查询 366 天。')
        return outsourcing_performance(request, start, end, warnings, **params)
    params = validated(PageInput, args)
    if action == 'tomorrow-readiness':
        from .analysis_readiness import tomorrow_readiness
        return tomorrow_readiness(request, now, warnings, **params)
    if action == 'delay-analysis':
        from .analysis_delay import delay_analysis
        return delay_analysis(request, now, warnings, **params)
    from .analysis_workshops import bottlenecks, workshop_load
    reader = {'workshop-load': workshop_load, 'bottlenecks': bottlenecks}[action]
    return reader(request, now, warnings, **params)


def read_analysis(request, action, args):
    if not enabled(request):
        raise PermissionDenied('当前连接无厂长生产分析权限。')
    warnings = []

    def guarded():
        with connection.execute_wrapper(preview_query):
            return _read(request, action, args, timezone.localtime(), warnings)

    data = available('生产分析', warnings, guarded)
    return data, list(dict.fromkeys(warnings))
