import os

from django.core.wsgi import get_wsgi_application


os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
# 标明这是网页进程，settings 据此给数据库操作加时间上限；要在载入 settings 之前写。
os.environ.setdefault("ERP_WEB_PROCESS", "1")
application = get_wsgi_application()
