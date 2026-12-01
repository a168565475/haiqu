"""Settings exclusively for the isolated ERP practice process."""
import re
from django.core.exceptions import ImproperlyConfigured
from .settings import *  # noqa: F403

if not re.fullmatch(r"haiqu_training_26170_[a-z0-9_]+", DATABASES["default"]["NAME"]) or DATABASES["default"]["NAME"].endswith("_base"):
    raise ImproperlyConfigured("Training must run against a dedicated learner database")

WORKSHOP_TRAINING_RUNNER = True
ROOT_URLCONF = "apps.workshop_reporting.training_native_urls"
DEBUG = False
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "[::1]"]
SESSION_COOKIE_NAME = "hq_training_session_" + os.environ["HQ_TRAINING_PORT"]
CSRF_COOKIE_NAME = "hq_training_csrf_" + os.environ["HQ_TRAINING_PORT"]
X_FRAME_OPTIONS = "DENY"
CONN_MAX_AGE = 0
DATABASES["default"]["CONN_MAX_AGE"] = 0
CACHES = {name: {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "practice-" + name}
          for name in CACHES}
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
MEDIA_ROOT = Path("/tmp/native-training") / DATABASES["default"]["NAME"] / "media"
BOM_NESTING_ROOT = MEDIA_ROOT.parent / "nesting"
CSRF_TRUSTED_ORIGINS = []
CORS_ALLOWED_ORIGINS = []
PUBLIC_STOCK_FLOW_ENABLED = PUBLIC_STOCK_ISSUES_ENABLED = True
DEV_AUTO_LOGIN_ENABLED = PURCHASE_TRACKING_WECOM_ENABLED = False
SECURE_SSL_REDIRECT = False
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = False

if os.environ.get("HQ_TRAINING_PUBLIC_ORIGIN"):
    ALLOWED_HOSTS = ["training.erp.cnhitree.com"]
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = True
    SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = True
