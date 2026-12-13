"""新版申请的提交、退回重提与厂长审核；不改写历史单据状态。"""
from apps.access_control.module_policy import can_sample
import hashlib
import json
from pathlib import Path

from django.db import connection, transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError
from apps.core.api.concurrency import require_matching_etag
from apps.core.api.exceptions import Conflict
from apps.core.numbering import next_business_number
from apps.customers.services import model_snapshot
from apps.customers.selectors import accessible_customers
from apps.files.cleanup import release_file_after_commit
from apps.files.uploads import save_scanned_image
from apps.files.models import USABLE_FILE_SCAN_STATUSES
from apps.quotations.models import QuotationLine
from .form_selectors import resolve_form_source, inquiry_reference_images
from .form_services import _source_relations, _validate_source_tampering, _legacy_datetime
from .models import SampleItem, SampleProduct, SampleRequest, SampleRequestStatus
from .services import SAMPLE_FIELDS, _write_sample_records, sample_product_values_from_source
from .product_attributes import split_product_specification, sample_product_attributes, sample_product_specification_display
from .catalog_products import apply_catalog_selection
from .application_fields import is_sample_salesperson, request_number_values


def application_actions(sample, request):
    from .material_services import material_actions
    actor = getattr(request, 'employee', None) if request else None
    active = bool(actor and sample.archived_at is None and (not sample.customer_account_id or sample.customer_account.archived_at is None))
    can_resubmit = bool(active and sample.status == SampleRequestStatus.APPLICATION_RETURNED and request.user.has_perm('samples.add_samplerequest') and (request.user.is_superuser or actor.pk in [sample.requested_by_employee_id, sample.owner_employee_id]))
    if can_resubmit:
        source_permission = 'quotations.view_quotationversion' if sample.source_quotation_version_id else 'inquiries.view_inquiry' if sample.source_inquiry_id else None
        can_resubmit = (not source_permission or request.user.has_perm(source_permission)) and (not sample.customer_account_id or not is_sample_salesperson(request) or accessible_customers(request, 'add_samplerequest').filter(pk=sample.customer_account_id, archived_at__isnull=True).exists())
    return {
        **material_actions(sample, request),
        'is_application': bool(sample.application_payload_hash),
        'can_edit_products': bool(active and sample.application_payload_hash and can_sample(request, sample, 'samples.complete_sample_requirements')),
        'can_director_review': bool(active and sample.status == SampleRequestStatus.DIRECTOR_REVIEW and can_sample(request, sample, 'samples.review_sample_application')),
        'can_resubmit': bool(can_resubmit),
    }


def _fingerprint(data, uploaded_file):
    normalized = {key: str(value.pk) if hasattr(value, 'pk') else value for key, value in data.items() if key != 'idempotency_key'}
    if uploaded_file:
        digest = hashlib.sha256()
        for chunk in uploaded_file.chunks():
            digest.update(chunk)
        uploaded_file.seek(0)
        normalized['image_hash'] = digest.hexdigest()
    return hashlib.sha256(json.dumps(normalized, sort_keys=True, default=str).encode()).hexdigest()


def _factory_creator(request, actor):
    from apps.access_control.selectors import current_assignments
    from apps.core.auth import active_employee_for
    return bool(actor and active_employee_for(request.user) == actor
                and request.user.has_perm('samples.review_sample_application')
                and current_assignments(actor).filter(role_profile__role_code='FACTORY_MANAGER').exists())


@transaction.atomic
def submit_application(*, data, uploaded_file, request, sample_id=None):
    actor = getattr(request, 'employee', None)
    if actor is None or not request.user.has_perm('samples.add_samplerequest'):
        raise PermissionDenied('提交申请需要创建权限和有效员工档案。')
    data = dict(data)
    key = str(data.pop('idempotency_key'))
    fingerprint = _fingerprint(data, uploaded_file)
    sample = None
    before = None
    if sample_id:
        sample = SampleRequest.objects.select_for_update().get(pk=sample_id)
        if not application_actions(sample, request)['can_resubmit']:
            raise PermissionDenied('只有被退回申请的业务员或申请人可以修改重提。')
        require_matching_etag(request, sample)
        before = model_snapshot(sample, SAMPLE_FIELDS)
    else:
        # 同一创建键串行化，网络重试和并发双击只生成一份申请。
        with connection.cursor() as cursor:
            cursor.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))', ['sample-application:' + key])
        existing = SampleRequest.objects.filter(creation_idempotency_key=key).first()
        if existing:
            if existing.created_by_employee_id != actor.pk or existing.application_payload_hash != fingerprint or existing.archived_at is not None:
                raise Conflict('该提交标识已经使用且内容不同，请刷新列表核对申请。')
            return existing, True

    data.update(request_number_values(data.pop('manual_request_number'), sample))
    color = data.pop('product_color')
    if not is_sample_salesperson(request):
        data.update(customer_account=sample.customer_account if sample else None,
                    customer_contact=sample.customer_contact if sample else None)
    source_type, source_id = data.pop('source_type'), data.pop('source_id')
    source_product_id = data.pop('source_product_id')
    selected_product = data.pop('product', None)
    selection_values = {key: data.pop(key) for key in ('product_catalog_id', 'product_selection') if key in data}
    has_product_draft = bool((selection_values.get('product_selection') or {}).get('draft'))
    original_product = sample.products.get(line_number=1) if sample else None
    if sample:
        original_type = 'quotation' if sample.source_quotation_version_id else 'inquiry' if sample.source_inquiry_id else None
        if source_type != original_type:
            raise ValidationError({'source_type': '退回补充不能更换申请来源类型。'})
    relations = {}
    product_source = {}
    source_product_values = {}
    source_model = None
    if source_type:
        permission = 'inquiries.view_inquiry' if source_type == 'inquiry' else 'quotations.view_quotationversion'
        if not request.user.has_perm(permission):
            raise PermissionDenied('当前账号没有查看来源记录的权限。')
        if sample:
            # 重提延续提交时的来源快照，不因报价升级或询盘关闭而更换版本。
            original = sample.products.get(line_number=1)
            expected_id = sample.source_quotation_version_id if source_type == 'quotation' else sample.source_inquiry_id
            expected_product_id = original.source_quotation_line_id if source_type == 'quotation' else original.source_inquiry_item_id
            if source_id != expected_id or source_product_id != expected_product_id:
                raise ValidationError({'source_id': '退回补充不能更换申请来源或来源产品。'})
            relations = {field: getattr(sample, field) for field in ['customer_account', 'customer_contact', 'owner_employee', 'transaction_entity', 'source_inquiry', 'source_quotation_version']}
            source_product = {'product_name': original.product_name, 'specification': sample_product_specification_display(original), 'source_inquiry_item_id': original.source_inquiry_item_id, 'source_quotation_line_id': original.source_quotation_line_id}
            source_model = original
        else:
            context = resolve_form_source(request=request, source_type=source_type, source_id=source_id)
            relations = _source_relations(source_type, source_id)
            source_product = next((p for p in context['products'] if p['id'] == str(source_product_id)), None)
            source_model = (
                relations['inquiry_items'].get(str(source_product_id))
                if source_type == 'inquiry'
                else relations['quotation_lines'].get(str(source_product_id))
            )
        if not is_sample_salesperson(request):
            data.update(customer_account=relations['customer_account'], customer_contact=relations['customer_contact'])
        _validate_source_tampering(data, relations)
        if source_product is None or (not has_product_draft and (data['product_name'] != source_product['product_name'] or data['specification'] not in {
            source_product['specification'], split_product_specification(source_product['specification'])['specification'],
        })):
            raise ValidationError({'source_product_id': '产品必须与当前来源中的产品一致。'})
        product_source = {'source_inquiry_item_id': source_product['source_inquiry_item_id'], 'source_quotation_line_id': source_product['source_quotation_line_id']}
        if source_model is not None:
            source_values = sample_product_values_from_source(source_model)
            source_product_values = {
                field: source_values[field]
                for field in ['product', 'product_catalog', 'product_selection_snapshot', 'product_number_snapshot', 'product_code_snapshot', 'item_number_snapshot', 'material_snapshot', 'product_image']
            }
    elif selected_product is not None and (
        data['product_name'].strip() != selected_product.product_name
        or split_product_specification(data['specification'])['specification'] != selected_product.specification
    ):
        # 产品名称或规格改成了另一种产品身份，不能继续挂着原产品 ID。
        selected_product = None
    if not source_type and selected_product is not None:
        source_values = sample_product_values_from_source(selected_product)
        source_product_values = {
            field: source_values[field]
            for field in ['product', 'product_catalog', 'product_selection_snapshot', 'product_number_snapshot', 'product_code_snapshot', 'item_number_snapshot', 'material_snapshot', 'product_image']
        }
    if selected_product is not None:
        selection_values['product'] = selected_product
    uses_catalog = apply_catalog_selection(selection_values, existing=original_product, source=source_model if source_type and not has_product_draft else None)
    if uses_catalog:
        source_product_values.update(selection_values)
        data['product_name'] = source_product_values.pop('product_name')
        data['specification'] = source_product_values.pop('specification')
    elif 'product_catalog' in selection_values:
        source_product_values.update(selection_values)
    if sample and (sample.source_inquiry_id != (relations.get('source_inquiry').pk if relations.get('source_inquiry') else None) or sample.source_quotation_version_id != (relations.get('source_quotation_version').pk if relations.get('source_quotation_version') else None)):
        raise ValidationError({'source_id': '退回补充不能更换申请来源。'})

    if uploaded_file and (Path(uploaded_file.name).suffix.lower() not in {'.jpg', '.jpeg', '.png'} or not 0 < uploaded_file.size <= 5 * 1024 * 1024):
        raise ValidationError({'reference_image': '参考图片仅支持 JPG、PNG，且不超过 5MB。'})
    remove_image = data.pop('remove_reference_image')
    source_image_id = data.pop('source_reference_image_id', None)
    inherited_image = None
    if source_image_id:
        if uploaded_file or remove_image:
            raise ValidationError({'source_reference_image_id': '来源图片不能同时上传或移除。'})
        if source_type == 'inquiry':
            inherited_image = inquiry_reference_images(source_id, request).filter(pk=source_image_id).first()
        elif source_type == 'quotation':
            source_line = (
                QuotationLine.objects.filter(
                    pk=source_product_id,
                    quotation_version_id=source_id,
                    product_image_id=source_image_id,
                    product_image__scan_status__in=USABLE_FILE_SCAN_STATUSES,
                    product_image__archived_at__isnull=True,
                )
                .select_related('product_image')
                .first()
            )
            inherited_image = source_line.product_image if source_line else None
        if inherited_image is None:
            raise ValidationError({'source_reference_image_id': '来源图片不属于当前所选产品、已失效或没有查看权限，请重新选择。'})
    quantity = data.pop('quantity')
    product_fields = {field: data.pop(field) for field in ['product_name', 'specification', 'length_cm', 'armrest_width_cm', 'seat_width_cm', 'back_height_cm', 'seat_height_cm']}
    attributes = split_product_specification(product_fields['specification'])
    if source_type and source_model is not None and not has_product_draft:
        if sample:
            attributes = sample_product_attributes(source_model)
        elif source_type == 'inquiry':
            attributes = split_product_specification(source_model.specification)
            attributes['color'] = source_model.color or attributes['color']
            attributes['material'] = source_model.material or attributes['material']
        else:
            attributes = split_product_specification(source_model.specification_snapshot)
            attributes['color'] = source_model.color_snapshot or attributes['color']
            attributes['material'] = source_model.material_snapshot or attributes['material']
    product_fields['specification'] = attributes['specification']
    if uses_catalog:
        snapshot = source_product_values['product_selection_snapshot']
        product_fields['specification'] = snapshot['specification']
        attributes.update(specification=snapshot['specification'], color=snapshot.get('color_name', ''), material=snapshot.get('material', ''))
    if len(attributes['color']) > 200:
        raise ValidationError({'specification': '产品颜色不能超过 200 字。'})
    source_product_values['material_snapshot'] = attributes['material'] or source_product_values.get('material_snapshot', '')
    data.update({field: relations.get(field) for field in ['transaction_entity', 'source_inquiry', 'source_quotation_version']})
    directly_effective = sample_id is None and _factory_creator(request, actor)
    data.update(status=SampleRequestStatus.PENDING_COMPLETION if directly_effective else SampleRequestStatus.DIRECTOR_REVIEW,
                submitted_on=timezone.localdate(), requested_due_at=_legacy_datetime(data['sample_due_date']) if data['sample_due_date'] else None)
    saved_image = None
    try:
        if uploaded_file:
            saved_image = save_scanned_image(uploaded_file, actor, storage_folder='samples/application-references', field_label='参考图片')
        if sample is None:
            number = next_business_number('SAMPLE_INTAKE')
            sample = SampleRequest.objects.create(**data, intake_number=number, requested_at=timezone.now(), requested_by_employee=actor, created_by_employee=actor, creation_idempotency_key=key, application_payload_hash=fingerprint, reference_image=saved_image or inherited_image)
            product = SampleProduct.objects.create(sample_request=sample, line_number=1, **product_fields, **source_product_values, **product_source)
            SampleItem.objects.create(sample_request=sample, sample_product=product, line_number=1, product_description_snapshot=product.product_name, specification_snapshot=product.specification, product_color=color, color_card_snapshot=color.color_card, color_code_snapshot=color.color_code, color_name_snapshot=color.color_name, requested_quantity=quantity, sample_quantity=quantity, unit_code=product.product_selection_snapshot.get('unit_code', 'PCS'), **product_source)
        else:
            for field, value in data.items():
                setattr(sample, field, value)
            if saved_image or inherited_image or remove_image:
                release_file_after_commit(sample.reference_image_id)
                sample.reference_image = saved_image or inherited_image
            sample.save()
            product = sample.products.get(line_number=1)
            old_product_image_id = product.product_image_id
            if not source_type and not uses_catalog and selected_product is None and product.product_id is not None:
                # 正式产品改为自定义产品后，旧档案关联及派生快照不再适用。
                source_product_values = {
                    'product': None, 'product_number_snapshot': '', 'product_code_snapshot': '',
                    'item_number_snapshot': '', 'material_snapshot': '', 'product_image': None,
                }
                source_product_values['material_snapshot'] = attributes['material']
            for field, value in {**product_fields, **source_product_values, **product_source}.items():
                setattr(product, field, value)
            product.save()
            if product.product_image_id != old_product_image_id:
                release_file_after_commit(old_product_image_id)
            item = sample.items.get(line_number=1)
            for field, value in {**product_source, 'product_description_snapshot': product.product_name, 'specification_snapshot': product.specification, 'color_name_snapshot': attributes['color'], 'requested_quantity': quantity, 'sample_quantity': quantity}.items():
                setattr(item, field, value)
            item.unit_code = product.product_selection_snapshot.get('unit_code', 'PCS')
            item.product_color = color
            item.color_card_snapshot = color.color_card
            item.color_code_snapshot = color.color_code
            item.color_name_snapshot = color.color_name
            item.save()
        _write_sample_records(sample_request=sample,
            action='APPLICATION_EFFECTIVE' if directly_effective else 'APPLICATION_RESUBMITTED' if sample_id else 'APPLICATION_SUBMITTED',
            actor_employee=actor, request=request, before_data=before,
            note='有效FACTORY_MANAGER本人创建直接生效，进入待工厂完善；创建人与生效人为同一真实员工。' if directly_effective else '提交厂长确认。')
        from apps.inquiries.handling_time import sample_submitted
        sample_submitted(sample)
        return sample, False
    except Exception:
        if saved_image:
            # 数据事务在外层回滚；先移除未提交的物理文件，避免孤儿上传。
            from django.conf import settings
            path = (Path(settings.MEDIA_ROOT) / saved_image.storage_key).resolve()
            if path.is_relative_to(Path(settings.MEDIA_ROOT).resolve()):
                path.unlink(missing_ok=True)
        raise


@transaction.atomic
def review_application(*, sample_id, data, request, preview=False):
    sample = SampleRequest.objects.select_for_update().get(pk=sample_id)
    actor = getattr(request, 'employee', None)
    if not actor or not request.user.has_perm('samples.review_sample_application'):
        raise PermissionDenied('当前账号没有厂长审核权限。')
    require_matching_etag(request, sample)
    if not application_actions(sample, request)['can_director_review']:
        raise Conflict('该申请当前不在待厂长确认阶段，请刷新查看。')
    before = model_snapshot(sample, SAMPLE_FIELDS)
    sample.status = SampleRequestStatus.PENDING_COMPLETION if data['decision'] == 'approve' else SampleRequestStatus.APPLICATION_RETURNED
    sample.director_note = data['note'].strip()
    if preview:
        return sample
    sample.save(update_fields=['status', 'director_note', 'updated_at'])
    _write_sample_records(sample_request=sample, action='DIRECTOR_APPROVED' if data['decision'] == 'approve' else 'DIRECTOR_RETURNED', actor_employee=actor, request=request, before_data=before, note=sample.director_note)
    return sample
