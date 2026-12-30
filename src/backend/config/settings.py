import os
from datetime import date, time
import json
from pathlib import Path

from corsheaders.defaults import default_headers


BASE_DIR = Path(__file__).resolve().parent.parent


def env_bool(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


def env_list(name: str, default: str = "") -> list[str]:
    return [item.strip() for item in os.getenv(name, default).split(",") if item.strip()]


def env_date(name: str) -> date | None:
    value = os.getenv(name, "").strip()
    return date.fromisoformat(value) if value else None


SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", "django-insecure-development-only")
PRODUCTION_TASK_PMC_APPROVAL_ENABLED = env_bool("PRODUCTION_TASK_PMC_APPROVAL_ENABLED", False)
DEBUG = env_bool("DJANGO_DEBUG", True)
# 第 4 步仅独立环境开启；正式切换须等完整库存写入链验收。
PUBLIC_STOCK_ISSUES_ENABLED = env_bool("PUBLIC_STOCK_ISSUES_ENABLED", False)
PUBLIC_STOCK_FLOW_ENABLED = env_bool("PUBLIC_STOCK_FLOW_ENABLED", False)
TUBE_OUTSOURCING_ENABLED = env_bool("TUBE_OUTSOURCING_ENABLED", False)
# 采购风险记录和主动提醒先迁移、预览收件范围，再明确启用；只读列表不依赖此开关。
PURCHASE_TRACKING_ENABLED = env_bool("PURCHASE_TRACKING_ENABLED", False)
# 时间规则独立迁移后启用；关闭时保留原采购提醒判定。
PURCHASE_TRACKING_POLICY_ENABLED = env_bool("PURCHASE_TRACKING_POLICY_ENABLED", False)
# 采购企微外发须另行明确启用；关闭仍保留页面和站内提醒。
PURCHASE_TRACKING_WECOM_ENABLED = env_bool("PURCHASE_TRACKING_WECOM_ENABLED", False)
# 财务切账日（YYYY-MM-DD）：这天及以前的往来都算在期初余额里，不能在 ERP 再确认。不填则以已录入的期初为准。
FINANCE_PAYABLE_CUT_OFF_DATE = env_date("FINANCE_PAYABLE_CUT_OFF_DATE")
PUBLIC_STOCK_CUTOVER_ALLOWED_TARGETS = json.loads(os.getenv("PUBLIC_STOCK_CUTOVER_ALLOWED_TARGETS", "[]"))
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,backend")

INSTALLED_APPS = [
    "apps.assistant_api",
    "apps.journal_mcp",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "corsheaders",
    "django_filters",
    "rest_framework",
    "drf_spectacular",
    "apps.core",
    "apps.reference_data",
    "apps.products",
    "apps.material_catalog",
    "apps.product_catalog",
    "apps.organizations",
    "apps.access_control",
    "apps.knowledge_base",
    "apps.files",
    "apps.workflow",
    "apps.customers",
    "apps.inquiries",
    "apps.quotations",
    "apps.samples",
    "apps.sales_orders",
    "apps.production_tasks",
    "apps.production_task_imports",
    "apps.production_scheduling",
    "apps.outsourcing",
    "apps.boms",
    "apps.procurement",
    "apps.inventory",
    "apps.material_issues",
    "apps.workshop_config",
    "apps.workshop_reporting",
    "apps.crm",
    "apps.audit",
    "apps.imports",
    "apps.preferences",
    "apps.email_accounts",
    "apps.wecom",
    "apps.attendance",
    "apps.finance",
    "apps.codex_connection",
    "apps.ai_gateway",
    "apps.mailer",
    "apps.outreach",
    "apps.assistant",
    "apps.business_purchasing",
    "apps.mobile_app",
]

# 只连接专属运行服务，不向 ERP 环境导入 Codex 认证文件或代理配置。
ASSISTANT_DELIVERY_RISK_DAYS = int(os.getenv("ASSISTANT_DELIVERY_RISK_DAYS", "7"))
ASSISTANT_SHOW_CUSTOMER_NAME = env_bool("ASSISTANT_SHOW_CUSTOMER_NAME")
ASSISTANT_RATE = os.getenv("ASSISTANT_RATE", "60/min")
# 厂长二、三期操作须显式开启，不影响原有的一期权限。
ASSISTANT_FACTORY_WRITE_OPERATIONS = frozenset(
    name.strip() for name in os.getenv("ASSISTANT_FACTORY_WRITE_OPERATIONS", "").split(",") if name.strip()
)
FACTORY_MCP_ORIGIN = os.getenv("FACTORY_MCP_ORIGIN", "http://127.0.0.1:8080" if DEBUG else "").rstrip("/")
FACTORY_WORK_ENABLED = env_bool("FACTORY_WORK_ENABLED", DEBUG and FACTORY_MCP_ORIGIN == "http://127.0.0.1:8080")
# 业务部的采购，和工厂采购无关；关着时接口 404、菜单不出现。
BUSINESS_PURCHASING_ENABLED = env_bool("BUSINESS_PURCHASING_ENABLED", False)
# 手机 App 的接口（/api/v1/app/），关着时一律 404。
MOBILE_APP_ENABLED = env_bool("MOBILE_APP_ENABLED", False)
# 手机上的版本低于最低版本时整屏挡住，只给下载入口。
MOBILE_APP_MIN_VERSION = os.getenv("MOBILE_APP_MIN_VERSION", "1.0.0").strip()
MOBILE_APP_LATEST_VERSION = os.getenv("MOBILE_APP_LATEST_VERSION", "1.0.0").strip()
MOBILE_APP_DOWNLOAD_URL = os.getenv("MOBILE_APP_DOWNLOAD_URL", "").strip()
# 登记过设备的会话从最近一次打开 App 算起的有效期；电脑端的会话不变。
MOBILE_APP_SESSION_AGE = 90 * 24 * 3600
FACTORY_WORK_READER_ENABLED = env_bool("FACTORY_WORK_READER_ENABLED", False)
FACTORY_WORK_WECOM_ENABLED = env_bool("FACTORY_WORK_WECOM_ENABLED", False)
FACTORY_INSPECTION_ENABLED = env_bool("FACTORY_INSPECTION_ENABLED", DEBUG and FACTORY_MCP_ORIGIN == "http://127.0.0.1:8080")
FACTORY_INSPECTION_SILENT = env_bool("FACTORY_INSPECTION_SILENT", False)
FACTORY_ANALYSIS_ENABLED = env_bool("FACTORY_ANALYSIS_ENABLED", DEBUG and FACTORY_MCP_ORIGIN == "http://127.0.0.1:8080")
FACTORY_COORDINATION_ENABLED = env_bool("FACTORY_COORDINATION_ENABLED", DEBUG and FACTORY_MCP_ORIGIN == "http://127.0.0.1:8080")
FACTORY_INSPECTION_INTERVAL = max(60, int(os.getenv("FACTORY_INSPECTION_INTERVAL", "600")))
FACTORY_INSPECTION_STALE_DAYS = max(1, int(os.getenv("FACTORY_INSPECTION_STALE_DAYS", "2")))
FACTORY_INSPECTION_ACK_HOURS = max(1, int(os.getenv("FACTORY_INSPECTION_ACK_HOURS", "2")))
FACTORY_INSPECTION_ESCALATE_HOURS = max(1, int(os.getenv("FACTORY_INSPECTION_ESCALATE_HOURS", "24")))
ASSISTANT_BRIEF_TIMES = {
    name: time.fromisoformat(os.environ[variable]).strftime("%H:%M") if os.getenv(variable) else None for name, variable in (
        ("morning", "ASSISTANT_BRIEF_MORNING"), ("evening", "ASSISTANT_BRIEF_EVENING"),
        ("unreported_after", "ASSISTANT_UNREPORTED_AFTER"),
    )
}

CODEX_RUNTIME_SOCKET = os.getenv("CODEX_RUNTIME_SOCKET", "/run/haiqu-codex/runtime.sock")
CODEX_RUNTIME_TIMEOUT = 5

MIDDLEWARE = [
    "apps.wecom.middleware.WeComOAuthSensitiveMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "apps.core.middleware.RequestIdMiddleware",
    "apps.core.request_log.RequestLogMiddleware",
    "apps.core.debug_timing.ProductionReadTimingMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "apps.core.middleware.IdentitySwitchSessionMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "apps.core.middleware.IdentitySwitchGuardMiddleware",
    "apps.core.middleware.ErpSessionAccessMiddleware",
    "apps.inventory.cutover_middleware.PublicStockCutoverMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {"wecom_access": {"()": "apps.core.logging.WeComAccessLogFilter"},
                "finance_access": {"()": "apps.finance.logging.FinanceAccessLogFilter"}},
    "formatters": {
        "django.server": {
            "()": "django.utils.log.ServerFormatter", "format": "[{server_time}] {message}", "style": "{",
        },
        "plain": {"format": "%(message)s"},
    },
    "handlers": {
        "django.server": {
            "class": "logging.StreamHandler", "level": "INFO", "formatter": "django.server",
            "filters": ["wecom_access", "finance_access"],
        },
        "requests": {"class": "logging.StreamHandler", "formatter": "plain"},
    },
    "loggers": {"erp.requests": {"handlers": ["requests"], "level": "WARNING", "propagate": False},
                "assistant_api.access": {"handlers": ["django.server"], "level": "INFO", "propagate": False}, "django.server": {"handlers": ["django.server"], "level": "INFO", "propagate": False}},
}

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

# 只限制网页进程（见 config/wsgi.py）：卡住的操作到点就放弃，不再一直占着数据和进程。
# 等锁 15 秒，单条语句和事务空闲各 60 秒；数据库升级、核对命令和后台任务不受限。
WEB_DATABASE_LIMITS = (
    "-c lock_timeout=15s -c statement_timeout=60s -c idle_in_transaction_session_timeout=60s"
    if env_bool("ERP_WEB_PROCESS", False) else ""
)

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.getenv("POSTGRES_DB", "haiqu_erp"),
        "USER": os.getenv("POSTGRES_USER", "haiqu"),
        "PASSWORD": os.getenv("POSTGRES_PASSWORD", ""),
        "HOST": os.getenv("POSTGRES_HOST", "postgres"),
        "PORT": os.getenv("POSTGRES_PORT", "5432"),
        "CONN_MAX_AGE": 60,
        # 查询都很短，JIT 编译反而更慢（获客公司列表 5.5 秒，关掉后 0.1 秒）。
        # 这里的参数会盖掉 PGOPTIONS，所以要带上它，发布核对时的只读保护才有效。
        "OPTIONS": {"options": f"{os.getenv('PGOPTIONS', '')} -c jit=off {WEB_DATABASE_LIMITS}".strip()},
        "TEST": {"NAME": os.getenv("POSTGRES_TEST_DB") or None},
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

AUTHENTICATION_BACKENDS = ["apps.core.auth.ErpModelBackend"]

# Stage-gated rollout: enable only after migration and reviewed activation.
ACCESS_MANAGEMENT_ENABLED = env_bool("ACCESS_MANAGEMENT_ENABLED", False)
SALES_ACCESS_ENABLED = env_bool("SALES_ACCESS_ENABLED", False)
MODULE_ACCESS_ENABLED = env_bool("MODULE_ACCESS_ENABLED", False)
ACCESS_RESOURCE_SCOPES_ENABLED = env_bool("ACCESS_RESOURCE_SCOPES_ENABLED", False)
CONFIRMED_ROLE_POLICY_ENABLED = env_bool("CONFIRMED_ROLE_POLICY_ENABLED", False)
CONFIRMED_ADMIN_ROLE_CODE = os.getenv("CONFIRMED_ADMIN_ROLE_CODE", "ROLE_C13D18A990C54B1CB0561F0E3C1B09D4").strip()
WORK_REPORT_DELETION_ENABLED = env_bool("WORK_REPORT_DELETION_ENABLED", False)
WORK_REPORT_HISTORY_ENABLED = env_bool("WORK_REPORT_HISTORY_ENABLED", False)

LANGUAGE_CODE = "zh-hans"
TIME_ZONE = "Asia/Shanghai"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
MEDIA_ROOT = BASE_DIR / "media"
PRODUCTION_IMPORT_ROOT = Path(os.environ.get("PRODUCTION_IMPORT_ROOT", str(BASE_DIR / "private" / "production-task-imports")))
MEDIA_URL = "/media/"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

CORS_ALLOWED_ORIGINS = env_list(
    "CORS_ALLOWED_ORIGINS",
    "http://localhost:8080,http://127.0.0.1:8080",
)
CORS_ALLOW_CREDENTIALS = True
CORS_ALLOW_HEADERS = (*default_headers, "if-match", "x-identity-version", "idempotency-key")
CORS_EXPOSE_HEADERS = ["ETag", "X-Export-Count"]

# 同一台电脑同时跑两套 ERP（如本机获客开发环境）时，用不同的 cookie 名避免互相挤掉登录；默认值不变。
SESSION_COOKIE_NAME = os.getenv("DJANGO_SESSION_COOKIE_NAME", "sessionid")
CSRF_COOKIE_NAME = os.getenv("DJANGO_CSRF_COOKIE_NAME", "csrftoken")
CSRF_TRUSTED_ORIGINS = env_list(
    "CSRF_TRUSTED_ORIGINS",
    "http://localhost:8080,http://127.0.0.1:8080",
)

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "apps.core.api.authentication.ApiSessionAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
        "apps.core.api.permissions.HasActiveEmployee",
    ],
    "DEFAULT_FILTER_BACKENDS": ["django_filters.rest_framework.DjangoFilterBackend"],
    "DEFAULT_PAGINATION_CLASS": "apps.core.api.pagination.StandardPageNumberPagination",
    "PAGE_SIZE": 20,
    "EXCEPTION_HANDLER": "apps.core.api.exceptions.api_exception_handler",
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "SEARCH_PARAM": "q",
    "DEFAULT_RENDERER_CLASSES": [
        "rest_framework.renderers.JSONRenderer",
        "rest_framework.renderers.BrowsableAPIRenderer",
    ],
}

SPECTACULAR_SETTINGS = {
    "TITLE": "haiqu ERP CRM API",
    "DESCRIPTION": "haiqu ERP 第一阶段客户 CRM API V1",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "COMPONENT_SPLIT_REQUEST": True,
    "ENUM_NAME_OVERRIDES": {
        "ContactStatusEnum": "apps.customers.models.ContactStatus.choices",
        "TaskStatusEnum": "apps.workflow.models.TaskStatus.choices",
        "InquiryStatusEnum": "apps.inquiries.models.InquiryStatus.choices",
        "ApprovalStatusEnum": "apps.workflow.models.ApprovalStatus.choices",
        "QuotationVersionStatusEnum": "apps.quotations.models.QuotationVersionStatus.choices",
        "SampleRequestStatusEnum": "apps.samples.models.SampleRequestStatus.choices",
        "SalesOrderStatusEnum": "apps.sales_orders.models.SalesOrderStatus.choices",
        "ProductionTaskStatusEnum": "apps.production_tasks.models.ProductionTaskStatus.choices",
        "BomStatusEnum": "apps.boms.models.BomStatus.choices",
        "BomCreationMethodEnum": "apps.boms.models.BomCreationMethod.choices",
        "SupplierTypeEnum": "apps.procurement.models.SupplierType.choices",
        "SupplierCategoryEnum": "apps.procurement.models.SupplierCategory.choices",
        "SupplierPaymentCycleEnum": "apps.procurement.models.SupplierPaymentCycle.choices",
        "InventoryRecordStatusEnum": "apps.inventory.models.RecordStatus.choices",
        "WarehouseTypeEnum": "apps.inventory.models.WarehouseType.choices",
        "WorkshopConfigRecordStatusEnum": "apps.workshop_config.models.RecordStatus.choices",
        "WorkshopEmployeeStatusEnum": "apps.workshop_config.models.WorkshopEmployeeStatus.choices",
        "WorkshopCraftTypeEnum": "apps.workshop_config.models.CraftType.choices",
        "ProductionScheduleStatusEnum": "apps.production_scheduling.models.ScheduleStatus.choices",
        "ProductionPlanCategoryEnum": "apps.workshop_config.models.PlanCategory.choices",
        "CustomerTransferStatusEnum": "apps.customers.models.TransferStatus.choices",
        "CustomerDuplicateCaseStatusEnum": "apps.customers.models.DuplicateCaseStatus.choices",
        "CustomerDuplicateDecisionEnum": "apps.customers.models.DuplicateDecision.choices",
        "CustomerMergeStatusEnum": "apps.customers.models.MergeStatus.choices",
        "ComplaintStatusEnum": "apps.customers.models.ComplaintStatus.choices",
    },
}

REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379/0")

# 独立配置缓存，避免改变认证/会话等其他缓存策略。
CACHES = {
    "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"},
    "bom_import": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": REDIS_URL,
        "KEY_PREFIX": "haiqu:bom-import:v1",
        "OPTIONS": {"socket_connect_timeout": 2, "socket_timeout": 2},
    },
    "configuration": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": REDIS_URL,
        "KEY_PREFIX": "haiqu:configuration:v1",
        "OPTIONS": {"socket_connect_timeout": 0.2, "socket_timeout": 0.2},
    },
    "wecom": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": REDIS_URL,
        "KEY_PREFIX": "haiqu:wecom:v1",
        "OPTIONS": {"socket_connect_timeout": 2, "socket_timeout": 2},
    },
    "mobile_app": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": REDIS_URL,
        "KEY_PREFIX": "haiqu:mobile-app:v1",
        "OPTIONS": {"socket_connect_timeout": 0.2, "socket_timeout": 0.2},
    },
}

CLAMAV_HOST = os.getenv("CLAMAV_HOST", "clamav")
CLAMAV_PORT = int(os.getenv("CLAMAV_PORT", "3310"))
CLAMAV_TIMEOUT = float(os.getenv("CLAMAV_TIMEOUT", "15"))
# 默认开启；内部开发环境可通过 .env 显式关闭，文件仍保留格式、签名、大小和权限校验。
FILE_VIRUS_SCAN_ENABLED = env_bool("FILE_VIRUS_SCAN_ENABLED", True)
CONTACT_IMPORT_MAX_BYTES = int(os.getenv("CONTACT_IMPORT_MAX_BYTES", str(5 * 1024 * 1024)))
CONTACT_IMPORT_MAX_ROWS = int(os.getenv("CONTACT_IMPORT_MAX_ROWS", "500"))
BOM_IMPORT_MAX_BYTES = int(os.getenv("BOM_IMPORT_MAX_BYTES", str(100 * 1024 * 1024)))
# DXF 源文件只经鉴权接口访问，不放入公开 MEDIA_ROOT。
BOM_NESTING_ROOT = Path(os.getenv("BOM_NESTING_ROOT", str(BASE_DIR / "var" / "bom_nesting")))

# 账户级邮件 SMTP 授权码加密密钥。第一个用于写入，后续密钥用于轮换期解密。
EMAIL_ACCOUNT_FERNET_KEYS = env_list("EMAIL_ACCOUNT_FERNET_KEYS")

# 企业微信应用及消息回调凭据；与邮件账户密钥独立，首个写入、其余轮换解密。
WECOM_FERNET_KEYS = env_list("WECOM_FERNET_KEYS")
# 只控制企业微信业务通知，站内消息、登录和考勤同步不受影响。
WECOM_NOTIFICATIONS_ENABLED = env_bool("WECOM_NOTIFICATIONS_ENABLED", True)

# 仅用于本机开发演示。生产环境即使误设环境变量，也会因 DEBUG=False 而保持关闭。
DEV_AUTO_LOGIN_ENABLED = DEBUG and env_bool("DEV_AUTO_LOGIN_ENABLED", False)
# 本机“同步正式站数据”按钮。只在 compose.mac.yml 里打开；正式站 DEBUG=False，误设了也不会开。
LOCAL_PRODUCTION_SYNC_ROOT = (
    BASE_DIR / "var" / "local_sync" if DEBUG and env_bool("LOCAL_PRODUCTION_SYNC_ENABLED", False) else None
)
DEV_AUTO_LOGIN_USERNAME = os.getenv("DEV_AUTO_LOGIN_USERNAME", "admin").strip()
DEV_AUTO_LOGIN_ALLOWED_HOSTS = env_list(
    "DEV_AUTO_LOGIN_ALLOWED_HOSTS",
    "localhost,127.0.0.1,[::1]",
)

# 获客开发信模块（apps.outreach / apps.mailer / apps.ai_gateway）。
# 环境：development / test / production；非生产环境只能发信到 OUTREACH_DEV_SMTP_HOSTS。
OUTREACH_ENVIRONMENT = os.getenv("OUTREACH_ENVIRONMENT", "development").strip().lower()
# 生产外发总开关，默认关闭。
OUTREACH_SEND_ENABLED = env_bool("OUTREACH_SEND_ENABLED", False)
OUTREACH_DEV_SMTP_HOSTS = env_list("OUTREACH_DEV_SMTP_HOSTS", "mailpit,localhost,127.0.0.1")
# 收信（M4）：非生产环境只能连这些 IMAP 主机；每个邮箱多久读一次；第一次读信往回读几天。
OUTREACH_DEV_IMAP_HOSTS = env_list("OUTREACH_DEV_IMAP_HOSTS", "imap-dev,localhost,127.0.0.1")
# 真实邮箱测试（M6-T1）：非生产环境也可以连这些真实邮件服务器，但发信只能发给 OUTREACH_TEST_RECIPIENTS 里的地址。
OUTREACH_DEV_REAL_SMTP_HOSTS = env_list("OUTREACH_DEV_REAL_SMTP_HOSTS", "")
OUTREACH_DEV_REAL_IMAP_HOSTS = env_list("OUTREACH_DEV_REAL_IMAP_HOSTS", "")
OUTREACH_TEST_RECIPIENTS = env_list("OUTREACH_TEST_RECIPIENTS", "")
# 发件地址自动暂停（M6-T4）：最近 24 小时至少发了这么多封、硬退信率超过这个比例就暂停；收到投诉直接暂停。
OUTREACH_PAUSE_MIN_SENT = int(os.getenv("OUTREACH_PAUSE_MIN_SENT", "20"))
OUTREACH_PAUSE_BOUNCE_RATE = float(os.getenv("OUTREACH_PAUSE_BOUNCE_RATE", "0.05"))
OUTREACH_IMAP_FIRST_DAYS = int(os.getenv("OUTREACH_IMAP_FIRST_DAYS", "7"))
# 本机测试收信服务器的邮件目录（drop_test_inbound 用）。
OUTREACH_DEV_IMAP_DIR = os.getenv("OUTREACH_DEV_IMAP_DIR", "/imap-data")
OUTREACH_MAILBOX_FERNET_KEYS = env_list("OUTREACH_MAILBOX_FERNET_KEYS", "")
# 退订链接等对外地址的前缀（收件人能打开的 ERP 地址）；生产必须改成正式域名。
OUTREACH_PUBLIC_BASE_URL = os.getenv("OUTREACH_PUBLIC_BASE_URL", "http://localhost:8080").strip()
# 开发信落款里的我方公司名。
OUTREACH_SENDER_COMPANY = os.getenv("OUTREACH_SENDER_COMPANY", "Zhejiang Hitree Leisure Products Co., Ltd.").strip()
# 外部服务实现：fake 为不联网的假实现，真实实现按阶段加入。
OUTREACH_LLM_PROVIDER = os.getenv("OUTREACH_LLM_PROVIDER", "fake").strip().lower()
# OpenAI（D10）。型号不写死，按账号可用的型号配置。
OUTREACH_OPENAI_API_KEY = os.getenv("OUTREACH_OPENAI_API_KEY", "").strip()
OUTREACH_OPENAI_MODEL = os.getenv("OUTREACH_OPENAI_MODEL", "").strip()
OUTREACH_OPENAI_BASE_URL = os.getenv("OUTREACH_OPENAI_BASE_URL", "https://api.openai.com/v1").strip()
OUTREACH_OPENAI_TIMEOUT = float(os.getenv("OUTREACH_OPENAI_TIMEOUT", "60"))
OUTREACH_KB_PROVIDER = os.getenv("OUTREACH_KB_PROVIDER", "fake").strip().lower()
# obsidian：知识库目录（里面有 wiki/）；草稿页是否也用（D19：本机先用）；写开发信时给模型看的页面（按标题）。
OUTREACH_KB_DIR = os.getenv("OUTREACH_KB_DIR", "").strip()
OUTREACH_KB_INCLUDE_DRAFTS = os.getenv("OUTREACH_KB_INCLUDE_DRAFTS", "").strip().lower() in {"1", "true", "yes"}
OUTREACH_KB_LETTER_PAGES = env_list("OUTREACH_KB_LETTER_PAGES", "产品与买家匹配,产品目录与型号系列,对外事实使用规则")
# 自动找客户时给模型看的知识库页面（什么样的公司是目标客户）。
OUTREACH_KB_SEARCH_PAGES = env_list("OUTREACH_KB_SEARCH_PAGES", "目标客户类型")
OUTREACH_MAIL_TRANSPORT = os.getenv("OUTREACH_MAIL_TRANSPORT", "fake").strip().lower()
OUTREACH_SEARCH_PROVIDER = os.getenv("OUTREACH_SEARCH_PROVIDER", "fake").strip().lower()
OUTREACH_PAGE_FETCHER = os.getenv("OUTREACH_PAGE_FETCHER", "fake").strip().lower()
# 读官网的闸门：非生产环境只能读这些本机测试网站（「*.test」= 所有 .test 结尾的域名）。
OUTREACH_DEV_WEB_HOSTS = env_list("OUTREACH_DEV_WEB_HOSTS", "*.test,localhost,127.0.0.1")
# 官网核验每分钟最多核验几家（后台排队）。
OUTREACH_VERIFY_PER_MINUTE = int(os.getenv("OUTREACH_VERIFY_PER_MINUTE", "10"))
# 批量生成开发信每分钟最多生成几组（每组 2 次 AI 调用）。
OUTREACH_GENERATE_PER_MINUTE = int(os.getenv("OUTREACH_GENERATE_PER_MINUTE", "4"))
# 获客后台同时跑几个搜索（每个搜索大部分时间在等 OpenAI 联网搜索）
OUTREACH_SEARCH_THREADS = max(1, int(os.getenv("OUTREACH_SEARCH_THREADS", "4")))
