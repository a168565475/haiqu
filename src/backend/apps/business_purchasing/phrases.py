"""常用内容：录单时能直接挑的品名、规格、备注和包装方式。录单新写的自动记进来，在采购设置里删改。"""
from django.db import IntegrityError, transaction
from django.db.models import F
from rest_framework.exceptions import ValidationError

from apps.core.audit import write_audit_log

from .emphasis import plain
from .lookup import find_or_404
from .models import BizPhrase, PhraseKind

LIMIT = 500


def order_phrases(order):
    """这张单子上写了哪些能再用的话。太长的多半只管这一单，不收。"""
    found = set()

    def add(kind, text, label=""):
        text = plain(text).strip()
        if text and len(text) <= LIMIT:
            found.add((kind, label, text))

    for product in order.products.all():
        add(PhraseKind.PRODUCT, product.name)
        add(PhraseKind.NOTE, product.note)
        for row in product.specs:
            if row["label"]:
                add(PhraseKind.SPEC, row["value"], row["label"])
    for clause in order.clauses:
        add(PhraseKind.PACKING, clause.get("fill", ""))
    return found


def remember(found):
    """没有的记进来，有的用过次数加一，用得多的排前面。"""
    groups = {}
    for kind, label, text in sorted(found):
        groups.setdefault((kind, label), []).append(text)
    for (kind, label), texts in groups.items():
        BizPhrase.objects.bulk_create([BizPhrase(kind=kind, label=label, text=text) for text in texts], ignore_conflicts=True)
        BizPhrase.objects.filter(kind=kind, label=label, text__in=texts).update(used_count=F("used_count") + 1)


def phrase_payload(phrase):
    return {"id": str(phrase.pk), "kind": phrase.kind, "label": phrase.label, "text": phrase.text,
            "used_count": phrase.used_count, "is_default": phrase.is_default}


def _audit(request, phrase, action):
    write_audit_log(object_type="BIZ_PHRASE", object_id=phrase.pk, action=action, actor_employee=request.employee,
                    after_data={"kind": phrase.kind, "label": phrase.label, "text": phrase.text, "is_default": phrase.is_default},
                    request=request)


@transaction.atomic
def save_phrase(request, data, pk=None):
    phrase = find_or_404(BizPhrase.objects.select_for_update(), "条常用内容", pk=pk) if pk else BizPhrase()
    phrase.kind, phrase.text = data["kind"], data["text"]
    phrase.label = data["label"] if phrase.kind == PhraseKind.SPEC else ""
    phrase.is_default = data["is_default"] and phrase.kind == PhraseKind.PACKING
    if phrase.kind == PhraseKind.SPEC and not phrase.label:
        raise ValidationError({"label": "请填写是哪一项规格。"})
    if phrase.is_default:
        BizPhrase.objects.filter(kind=phrase.kind, is_default=True).exclude(pk=phrase.pk).update(is_default=False)
    try:
        with transaction.atomic():
            phrase.save()
    except IntegrityError as exc:
        raise ValidationError({"text": "这一条已经有了。"}) from exc
    _audit(request, phrase, "UPDATE" if pk else "CREATE")
    return phrase


@transaction.atomic
def delete_phrase(request, pk):
    phrase = find_or_404(BizPhrase.objects.select_for_update(), "条常用内容", pk=pk)
    _audit(request, phrase, "DELETE")
    phrase.delete()
