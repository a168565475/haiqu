from .write_tasks import bind_task, bind_sample, TASK_PERMISSIONS
from .write_schedules import bind_schedule, SCHEDULE_PERMISSIONS
from .write_tubes import bind_tube, TUBE_PERMISSIONS
from .write_wages import bind_site_wage, bind_wage, SITE_WAGE_ACTIONS, WAGE_PERMISSIONS
from .write_workshop import bind_punch, bind_assignment

OPERATIONS = {
    **{name:(permission, bind_task) for name, permission in TASK_PERMISSIONS.items()},
    **{name:(permission, bind_schedule) for name, permission in SCHEDULE_PERMISSIONS.items()},
    **{name:(permission, bind_wage) for name, permission in WAGE_PERMISSIONS.items()},
    **{name:(permission, bind_tube) for name, permission in TUBE_PERMISSIONS.items()},
    'punch-group':('workshop_reporting.add_workreport', bind_punch),
    'punch-row':('workshop_reporting.add_workreport', bind_punch),
    'assignment-adjust':('workshop_reporting.add_workreport', bind_assignment),
    'sample-review':('samples.review_sample_application', bind_sample),
}

# 只给 ERP 站内的智能体用，外部连接调不到
SITE_ONLY = {
    **{name:(permission, bind_site_wage) for name, (permission, _) in SITE_WAGE_ACTIONS.items()},
    'punch-submit':('workshop_reporting.add_workreport', bind_punch),
}
