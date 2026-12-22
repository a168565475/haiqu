from django.db.models import Prefetch

from apps.production_scheduling.selectors import accessible_production_schedules

from .models import OutsourcingFactory, OutsourcingFactoryCraft


def factories_with_context(queryset=None):
    queryset = queryset if queryset is not None else OutsourcingFactory.objects.all()
    return queryset.prefetch_related(
        Prefetch(
            "craft_links",
            queryset=OutsourcingFactoryCraft.objects.select_related("craft").order_by("craft_name_snapshot", "id"),
            to_attr="prefetched_craft_links",
        )
    ).select_related("created_by_employee", "updated_by_employee")


def outsourcing_source_schedules(request, permission=None, craft_id=None):
    """Local source summaries for this operation; never grants the production API."""
    from apps.access_control.resource_scopes import current_permission, filter_crafts, has_resource_grant, has_legacy_permission
    from apps.production_scheduling.models import ProductionSchedule, ProductionScheduleProductCraft
    permission = permission or current_permission(request, 'outsourcing.view_outsourcingorder')
    from .source_access import source_grants
    from apps.access_control.resource_scopes import enabled
    if enabled() and any(source.get('scope') in {'MODULE', 'STOCK', 'WORKSHOP'}
                         for source in source_grants(request, permission)):
        sources = source_grants(request, permission)
        if any(source.get('scope') in {'MODULE', 'STOCK'} for source in sources):
            return ProductionSchedule.objects.all()
        ids = {pk for source in sources if source.get('scope') == 'WORKSHOP' for pk in source.get('resource_ids', [])}
        return ProductionSchedule.objects.filter(products__removed_at__isnull=True,
            products__crafts__removed_at__isnull=True, products__crafts__craft__workshop_id__in=ids).distinct()
    if not has_resource_grant(request, permission, 'CRAFT'):
        return accessible_production_schedules(request)
    links = filter_crafts(ProductionScheduleProductCraft.objects.filter(
        removed_at__isnull=True, schedule_product__removed_at__isnull=True), request, permission, include_legacy=False)
    if craft_id is not None:
        links = links.filter(craft_id=craft_id)
    queryset = ProductionSchedule.objects.filter(pk__in=links.values('schedule_product__schedule_id'))
    if has_legacy_permission(request, permission):
        queryset = queryset.distinct() | accessible_production_schedules(request).distinct()
    return queryset.distinct()
