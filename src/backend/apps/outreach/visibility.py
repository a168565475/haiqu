"""谁能看哪些线索公司、搜索和发送记录：有「查看和审核全部开发信」权限的人（管理员）看全部；其他人只看归自己的。

开发信、收到的邮件、发件邮箱、工作台本来就按这条规则分开，这里补上线索公司、搜索记录、导入批次和发送记录。
"""
from django.db.models import Q

SEE_ALL = "outreach.review_all_sequences"


def sees_all(user) -> bool:
    return bool(user and user.has_perm(SEE_ALL))


def companies(queryset, request):
    """线索公司：只留归当前员工负责的；没有负责人的只有管理员看得到。"""
    if sees_all(request.user):
        return queryset
    return queryset.filter(owner_employee=request.employee)


def search_runs(queryset, request):
    if sees_all(request.user):
        return queryset
    return queryset.filter(requested_by_employee=request.employee)


def import_batches(queryset, request):
    if sees_all(request.user):
        return queryset
    return queryset.filter(Q(uploaded_by_employee=request.employee) | Q(owner_employee=request.employee))


def sequences(queryset, request):
    """开发信：归谁的谁看，不跟着公司走。"""
    return queryset if sees_all(request.user) else queryset.filter(owner_employee=request.employee)


def inbound_links(queryset, request):
    """收到的信：分给谁的谁看；没对上人的只有管理员看得到。"""
    return queryset if sees_all(request.user) else queryset.filter(owner_employee=request.employee)


def visible_company_ids(request, ids) -> set:
    """给定一批公司 id，返回当前员工能看的那些。"""
    from .models import LeadCompany

    ids = [pk for pk in ids if pk]
    if not ids:
        return set()
    return set(companies(LeadCompany.objects.filter(pk__in=ids), request).values_list("pk", flat=True))


def sees_all_outbound(user) -> bool:
    return sees_all(user) or bool(user and user.has_perm("mailer.change_sendsettings"))


def outbound_messages(queryset, request):
    """发送记录：自己邮箱发出的，或自己开发信里的那几封（换过邮箱也算）；管发信设置的人也看全部。"""
    if sees_all_outbound(request.user):
        return queryset
    return queryset.filter(Q(mailbox__owner_employee=request.employee) | Q(draft__sequence__owner_employee=request.employee))
