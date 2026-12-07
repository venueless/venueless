import configparser
import os
import sys
from urllib.parse import urlparse

from django.utils.crypto import get_random_string
from kombu import Queue
from redis.asyncio.retry import Retry
from redis.backoff import ExponentialBackoff

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.environ.get("VENUELESS_DATA_DIR", os.path.join(BASE_DIR, "data"))
LOG_DIR = os.path.join(DATA_DIR, "logs")
MEDIA_ROOT = os.path.join(DATA_DIR, "media")
STATIC_ROOT = os.path.join(os.path.dirname(__file__), "static.dist")
FILE_UPLOAD_DIRECTORY_PERMISSIONS = 0o775
FILE_UPLOAD_PERMISSIONS = 0o644
FORMS_URLFIELD_ASSUME_HTTPS = True  # transitional for django 6.0

if not os.path.exists(DATA_DIR):
    os.mkdir(DATA_DIR)
if not os.path.exists(LOG_DIR):
    os.mkdir(LOG_DIR)
if not os.path.exists(MEDIA_ROOT):
    os.mkdir(MEDIA_ROOT)

config = configparser.RawConfigParser()
if "VENUELESS_CONFIG_FILE" in os.environ:
    config.read_file(open(os.environ.get("VENUELESS_CONFIG_FILE"), encoding="utf-8"))
else:
    config.read(
        [
            "/etc/venueless/venueless.cfg",
            os.path.expanduser("~/.venueless.cfg"),
            "venueless.cfg",
        ],
        encoding="utf-8",
    )

SECRET_KEY = os.environ.get(
    "VENUELESS_DJANGO_SECRET", config.get("django", "secret", fallback="")
)
if not SECRET_KEY:
    SECRET_FILE = os.path.join(DATA_DIR, ".secret")
    if os.path.exists(SECRET_FILE):
        with open(SECRET_FILE) as f:
            SECRET_KEY = f.read().strip()
    else:
        chars = "abcdefghijklmnopqrstuvwxyz0123456789!@#$%^&*(-_=+)"
        SECRET_KEY = get_random_string(50, chars)
        with open(SECRET_FILE, "w") as f:
            os.chmod(SECRET_FILE, 0o600)
            try:
                os.chown(SECRET_FILE, os.getuid(), os.getgid())
            except AttributeError:
                pass  # os.chown is not available on Windows
            f.write(SECRET_KEY)

debug_default = "runserver" in sys.argv
DEBUG = os.environ.get("VENUELESS_DEBUG", str(debug_default)) == "True"

MAIL_FROM = SERVER_EMAIL = DEFAULT_FROM_EMAIL = os.environ.get(
    "VENUELESS_MAIL_FROM",
    config.get("mail", "from", fallback="admin@localhost.venueless.org"),
)
if DEBUG:
    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
else:
    EMAIL_HOST = os.environ.get(
        "VENUELESS_MAIL_HOST", config.get("mail", "host", fallback="localhost")
    )
    EMAIL_PORT = int(
        os.environ.get("VENUELESS_MAIL_PORT", config.get("mail", "port", fallback="25"))
    )
    EMAIL_HOST_USER = os.environ.get(
        "VENUELESS_MAIL_USER", config.get("mail", "user", fallback="")
    )
    EMAIL_HOST_PASSWORD = os.environ.get(
        "VENUELESS_MAIL_PASSWORD", config.get("mail", "password", fallback="")
    )
    EMAIL_USE_TLS = os.environ.get("VENUELESS_MAIL_TLS", "False") == "True"
    EMAIL_USE_SSL = os.environ.get("VENUELESS_MAIL_SSL", "False") == "True"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends."
        + os.getenv(
            "VENUELESS_DB_TYPE",
            config.get("database", "backend", fallback="postgresql"),
        ),
        "NAME": os.getenv(
            "VENUELESS_DB_NAME", config.get("database", "name", fallback="venueless")
        ),
        "USER": os.getenv(
            "VENUELESS_DB_USER", config.get("database", "user", fallback="venueless")
        ),
        "PASSWORD": os.getenv(
            "VENUELESS_DB_PASS", config.get("database", "password", fallback="")
        ),
        "HOST": os.getenv(
            "VENUELESS_DB_HOST", config.get("database", "host", fallback="")
        ),
        "PORT": os.getenv(
            "VENUELESS_DB_PORT", config.get("database", "port", fallback="")
        ),
        "CONN_MAX_AGE": 0,
    }
}

redis_connection_kwargs = {
    "retry": Retry(ExponentialBackoff(), 3),
    "health_check_interval": 120,
}

if os.getenv("VENUELESS_REDIS_URLS", config.get("redis", "urls", fallback="")):
    REDIS_HOSTS = [
        {"address": u, **redis_connection_kwargs}
        for u in os.getenv(
            "VENUELESS_REDIS_URLS", config.get("redis", "urls", fallback="")
        ).split(",")
    ]
else:
    redis_auth = os.getenv(
        "VENUELESS_REDIS_AUTH",
        config.get("redis", "auth", fallback=""),
    )
    redis_url = (
        "redis://"
        + ((":" + redis_auth + "@") if redis_auth else "")
        + os.getenv(
            "VENUELESS_REDIS_HOST",
            config.get("redis", "host", fallback="127.0.0.1"),
        )
        + ":"
        + os.getenv(
            "VENUELESS_REDIS_PORT",
            config.get("redis", "port", fallback="6379"),
        )
        + "/"
        + os.getenv(
            "VENUELESS_REDIS_DB",
            config.get("redis", "db", fallback="0"),
        )
    )
    REDIS_HOSTS = [{"address": redis_url, **redis_connection_kwargs}]


CHANNEL_LAYERS = {
    "default": {
        "BACKEND": ("channels_redis.pubsub.RedisPubSubChannelLayer"),
        "CONFIG": {
            "hosts": REDIS_HOSTS,
            # If pubsub is used, redis ignores the database parameter, so we prefix instead to differentiate between
            # staging and production.
            "prefix": "venueless:{}:asgi:".format(
                config.get("redis", "db", fallback="0")
            ),
            "capacity": 10000,
        },
    },
}

SITE_URL = os.getenv(
    "VENUELESS_SITE_URL", config.get("venueless", "url", fallback="http://localhost")
)
ALLOWED_HOSTS = ["*"]

SHORT_URL = os.getenv(
    "VENUELESS_SHORT_URL", config.get("venueless", "short_url", fallback=SITE_URL)
)

if os.getenv("VENUELESS_COOKIE_DOMAIN", ""):
    CSRF_COOKIE_DOMAIN = os.getenv("VENUELESS_COOKIE_DOMAIN", "")

STATIC_URL = os.getenv(
    "VENUELESS_STATIC_URL", config.get("urls", "static", fallback="/static/")
)
MEDIA_URL = os.getenv(
    "VENUELESS_MEDIA_URL", config.get("urls", "media", fallback="/media/")
)

WEBSOCKET_PROTOCOL = os.getenv(
    "VENUELESS_WEBSOCKET_PROTOCOL", config.get("websocket", "protocol", fallback="wss")
)

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": "django.contrib.staticfiles.storage.ManifestStaticFilesStorage",
    },
}

nanocdn = os.getenv("VENUELESS_NANOCDN", config.get("urls", "nanocdn", fallback=""))
if nanocdn:
    NANOCDN_URL = nanocdn
    STORAGES["default"][
        "BACKEND"
    ] = "venueless.platforms.storage.nanocdn.NanoCDNStorage"

ZOOM_KEY = os.getenv("VENUELESS_ZOOM_KEY", config.get("zoom", "key", fallback=""))
ZOOM_SECRET = os.getenv(
    "VENUELESS_ZOOM_SECRET", config.get("zoom", "secret", fallback="")
)

DIGITALSAMBA_DOMAIN = os.getenv(
    "VENUELESS_DIGITALSAMBA_DOMAIN", config.get("digitalsamba", "domain", fallback="")
)
DIGITALSAMBA_TEAM = os.getenv(
    "VENUELESS_DIGITALSAMBA_TEAM", config.get("digitalsamba", "team", fallback="")
)
DIGITALSAMBA_KEY = os.getenv(
    "VENUELESS_DIGITALSAMBA_KEY",
    config.get(
        "digitalsamba",
        "key",
        fallback="key-not-set-but-a-long-string-is-needed-in-testing",
    ),
)
DIGITALSAMBA_RETENTION_DAYS = int(
    os.getenv(
        # DigitalSamba archives them for another 30 after deletion
        "VENUELESS_DIGITALSAMBA_RETENTION_DAYS",
        config.get("digitalsamba", "retention_days", fallback="30"),
    )
)

# Use with ?control_token= to access /control
CONTROL_SECRET = os.getenv(
    "VENUELESS_CONTROL_SECRET", config.get("control", "secret", fallback="")
)

STATSD_HOST = os.getenv(
    "VENUELESS_STATSD_HOST", config.get("statsd", "host", fallback="")
)
STATSD_PORT = os.getenv(
    "VENUELESS_STATSD_PORT", config.get("statsd", "port", fallback="9125")
)
STATSD_PREFIX = "venueless"


LINKEDIN_CLIENT_ID = os.getenv(
    "VENUELESS_LINKEDIN_CLIENT_ID", config.get("linkedin", "client_id", fallback="")
)
LINKEDIN_CLIENT_SECRET = os.getenv(
    "VENUELESS_LINKEDIN_CLIENT_SECRET",
    config.get("linkedin", "client_secret", fallback=""),
)


CACHES = {
    "default": {"BACKEND": "django.core.cache.backends.dummy.DummyCache"},
    "process": {
        # LocMemCache is async-safe, other cache backends are not, so we shouldn't ever replace this backend here!
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "unique-snowflake",
    },
}

INSTALLED_APPS = [
    "daphne",
    "django.contrib.contenttypes",
    "django.contrib.auth",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "channels",
    "corsheaders",
    "rest_framework",
    "djangoformsetjs",
    "venueless.core.CoreConfig",
    "venueless.api.ApiConfig",
    "venueless.live.LiveConfig",
    "venueless.graphs.GraphsConfig",
    "venueless.importers.ImportersConfig",
    "venueless.storage.StorageConfig",
    "venueless.social.SocialConfig",
    "venueless.zoom.ZoomConfig",
    "venueless.control.ControlConfig",
]

try:
    import django_extensions  # noqa

    INSTALLED_APPS.append("django_extensions")
except ImportError:
    pass

MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.common.CommonMiddleware",
    "venueless.control.middleware.SessionMiddleware",  # Conditional for /control and /social
    "venueless.control.middleware.AuthenticationMiddleware",  # Conditional for /control
    "venueless.control.middleware.MessageMiddleware",  # Conditional for /control
    "django.middleware.csrf.CsrfViewMiddleware",
    "venueless.middleware.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "venueless.urls"

if DEBUG:
    CORS_ORIGIN_REGEX_WHITELIST = [
        r"^http://localhost$",
        r"^http://localhost:\d+$",
    ]

X_FRAME_OPTIONS = "DENY"  # ignored by our own middleware
SECURE_BROWSER_XSS_FILTER = True
SECURE_CONTENT_TYPE_NOSNIFF = True
CSP_DEFAULT_SRC = ("'self'", "'unsafe-eval'")

SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

MESSAGE_STORAGE = "django.contrib.messages.storage.session.SessionStorage"

template_loaders = (
    "django.template.loaders.filesystem.Loader",
    "django.template.loaders.app_directories.Loader",
)
if not DEBUG:
    template_loaders = (("django.template.loaders.cached.Loader", template_loaders),)

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [
            os.path.join(DATA_DIR, "templates"),
            os.path.join(BASE_DIR, "templates"),
            os.path.join(BASE_DIR, "venueless/web/templates"),
        ],
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.i18n",
                "django.template.context_processors.media",
                "django.template.context_processors.request",
                "django.template.context_processors.static",
                "django.template.context_processors.tz",
                "django.contrib.messages.context_processors.messages",
                "django.template.context_processors.i18n",
            ],
            "loaders": template_loaders,
        },
    },
]

WSGI_APPLICATION = "venueless.wsgi.application"
ASGI_APPLICATION = "venueless.routing.application"

LANGUAGE_CODE = "en"
TIME_ZONE = "Europe/Berlin"
USE_I18N = True
USE_TZ = True

LANGUAGES = [
    ("en", "Englisch"),
    ("de", "Deutsch"),
]

LOCALE_PATHS = (os.path.join(os.path.dirname(__file__), "locale"),)

CSRF_COOKIE_NAME = "venueless_csrftoken"

DEBUG_TOOLBAR_PATCH_SETTINGS = False

DEBUG_TOOLBAR_CONFIG = {
    "JQUERY_URL": "",
}

INTERNAL_IPS = ("127.0.0.1", "::1")

loglevel = "DEBUG" if DEBUG else "INFO"

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "default": {
            "format": "%(asctime)s %(levelname)s %(thread)d %(name)s %(module)s %(message)s"
        },
    },
    "handlers": {
        "console": {
            "level": loglevel,
            "class": "logging.StreamHandler",
            "formatter": "default",
        },
        "file": {
            "level": loglevel,
            "class": "logging.FileHandler",
            "filename": os.path.join(LOG_DIR, "venueless.log"),
            "formatter": "default",
        },
    },
    "loggers": {
        "": {"handlers": ["file", "console"], "level": loglevel, "propagate": True},
        "django.request": {
            "handlers": ["file", "console"],
            "level": loglevel,
            "propagate": False,
        },
        "django.security": {
            "handlers": ["file", "console"],
            "level": loglevel,
            "propagate": False,
        },
        "django.db.backends": {
            "handlers": ["file", "console"],
            "level": loglevel,
            "propagate": False,
        },
    },
}

if DEBUG:
    import logging

    logging.getLogger("matplotlib").setLevel(logging.WARNING)

REST_FRAMEWORK = {
    "DEFAULT_PERMISSION_CLASSES": [
        "venueless.api.auth.NoPermission",
    ],
    "UNAUTHENTICATED_USER": "venueless.api.auth.AnonymousUser",
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "DEFAULT_VERSIONING_CLASS": "rest_framework.versioning.NamespaceVersioning",
    "PAGE_SIZE": 50,
    "DEFAULT_AUTHENTICATION_CLASSES": ("venueless.api.auth.WorldTokenAuthentication",),
    "DEFAULT_RENDERER_CLASSES": ("rest_framework.renderers.JSONRenderer",),
    "UNICODE_JSON": False,
}

STATICFILES_FINDERS = (
    "django.contrib.staticfiles.finders.FileSystemFinder",
    "django.contrib.staticfiles.finders.AppDirectoriesFinder",
)

STATICFILES_DIRS = (
    [os.path.join(BASE_DIR, "venueless/static")]
    if os.path.exists(os.path.join(BASE_DIR, "venueless/static"))
    else []
)

STATICI18N_ROOT = os.path.join(BASE_DIR, "venueless/static")

LOGIN_URL = LOGOUT_REDIRECT_URL = "control:login"
LOGIN_REDIRECT_URL = "/control/"

VENUELESS_COMMIT = os.environ.get("VENUELESS_COMMIT_SHA", "unknown")
VENUELESS_ENVIRONMENT = os.environ.get("VENUELESS_ENVIRONMENT", "unknown")

CELERY_BROKER_URL = REDIS_HOSTS[0]["address"]
CELERY_RESULT_BACKEND = REDIS_HOSTS[0]["address"]
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_TASK_DEFAULT_QUEUE = "default"
CELERY_TASK_QUEUES = (Queue("default", routing_key="default.#"),)
CELERY_TASK_ALWAYS_EAGER = os.environ.get("VENUELESS_CELERY_EAGER", "") == "true"

SENTRY_DSN = os.environ.get(
    "VENUELESS_SENTRY_DSN", config.get("sentry", "dsn", fallback="")
)
if SENTRY_DSN:
    import sentry_sdk
    from sentry_sdk.integrations.celery import CeleryIntegration
    from sentry_sdk.integrations.django import DjangoIntegration

    def _scrub_request_body(event, hint):
        # We replace top-level sensitive keys the way sentry-sdk 2.x used to
        data = event.get("request", {}).get("data")
        if isinstance(data, dict):
            for key in data:
                if isinstance(key, str) and any(
                    term in key.lower()
                    for term in (
                        "password",
                        "passwd",
                        "secret",
                        "token",
                        "auth",
                        "session",
                        "csrf",
                        "key",
                        "credential",
                        "cookie",
                    )
                ):
                    data[key] = "[Filtered]"
        return event

    sentry_sdk.init(
        dsn=SENTRY_DSN,
        integrations=[CeleryIntegration(), DjangoIntegration()],
        # Keep the privacy level of sentry-sdk 2.x with send_default_pii=False
        data_collection={
            "user_info": False,
            "cookies": {"mode": "off"},
            "http_headers": {
                "request": {"mode": "denylist", "terms": ["forwarded", "real-ip"]}
            },
            "http_bodies": ["incoming_request"],
            "stack_frame_variables": {"mode": "denylist"},
        },
        before_send=_scrub_request_body,
        debug=DEBUG,
        release=VENUELESS_COMMIT,
        environment=VENUELESS_ENVIRONMENT,
    )

CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_TASK_DEFAULT_QUEUE = "default"
CELERY_TASK_QUEUES = (
    Queue("default", routing_key="default.#"),
    Queue("longrunning", routing_key="longrunning.#"),
)
CELERY_TASK_TRACK_STARTED = True
DEFAULT_AUTO_FIELD = "django.db.models.AutoField"

LOGIN_URL = "/control/auth/login/"
LOGIN_REDIRECT_URL = "/control/"

ALLOW_HTTP_TO_PRIVATE_NETWORKS = config.getboolean(
    "urls",
    "allow_http_to_private_networks",
    fallback=os.environ.get("VENUELESS_ALLOW_HTTP_TO_PRIVATE_NETWORKS", "").lower()
    == "true",
)

if os.environ.get(
    "VENUELESS_OIDC_CLIENT_ID", config.get("oidc", "client_id", fallback="")
):
    AUTHENTICATION_BACKENDS = ("venueless.control.auth.OIDCAB",)
    ALLOW_LOGOUT_GET_METHOD = True
    OIDC_CREATE_USER = True
    OIDC_RP_CLIENT_ID = os.environ.get(
        "VENUELESS_OIDC_CLIENT_ID", config.get("oidc", "client_id", fallback="")
    )
    OIDC_RP_CLIENT_SECRET = os.environ.get(
        "VENUELESS_OIDC_CLIENT_SECRET", config.get("oidc", "client_secret", fallback="")
    )
    OIDC_RP_SIGN_ALGO = os.getenv(
        "VENUELESS_OIDC_RP_SIGN_ALGO",
        config.get("oidc", "rp_sign_algo", fallback="RS256"),
    )
    OIDC_OP_AUTHORIZATION_ENDPOINT = os.getenv(
        "VENUELESS_OIDC_AUTHORIZATION_ENDPOINT",
        config.get(
            "oidc",
            "authorization_endpoint",
            fallback="https://example.com/realms/master/protocol/openid-connect/auth",
        ),
    )
    OIDC_OP_TOKEN_ENDPOINT = os.getenv(
        "VENUELESS_OIDC_OP_TOKEN_ENDPOINT",
        config.get(
            "oidc",
            "op_token_endpoint",
            fallback="https://example.com/realms/master/protocol/openid-connect/token",
        ),
    )
    OIDC_OP_USER_ENDPOINT = os.getenv(
        "VENUELESS_OIDC_OP_USER_ENDPOINT",
        config.get(
            "oidc",
            "op_user_endpoint",
            fallback="https://example.com/realms/master/protocol/openid-connect/userinfo",
        ),
    )
    OIDC_OP_JWKS_ENDPOINT = os.getenv(
        "VENUELESS_OIDC_OP_JWKS_ENDPOINT",
        config.get(
            "oidc",
            "op_jwks_endpoint",
            fallback="https://example.com/realms/master/protocol/openid-connect/certs",
        ),
    )
    OIDC_OP_LOGOUT_ENDPOINT = os.getenv(
        "VENUELESS_OIDC_OP_LOGOUT_ENDPOINT",
        config.get(
            "oidc",
            "op_logout_endpoint",
            fallback="https://example.com/realms/master/protocol/openid-connect/logout",
        ),
    )
    OIDC_USE_PKCE = True
    OIDC_PKCE_CODE_CHALLENGE_METHOD = "S256"
    OIDC_RP_SCOPES = "openid email basic"
    OIDC_USERNAME_ALGO = "venueless.control.auth.generate_username"
    OIDC_REQUIRED_ROLES = ["restricted-access"]
    OIDC_OP_LOGOUT_URL_METHOD = "venueless.control.auth.provider_logout"
    OIDC_RENEW_ID_TOKEN_EXPIRY_SECONDS = 3600 * 24
    MIDDLEWARE.append("venueless.control.middleware.SessionRefresh")
    OIDC_CALLBACK_CLASS = "venueless.control.auth.CustomOIDCAuthenticationCallbackView"
    VENUELESS_MULTIFACTOR_REQUIRE = False
    # SessionRefresh middleware only checks on GET requests. To prevent a security issue on POST requests, we
    # set cookie age only slightly higher than the SSO interval.
    SESSION_COOKIE_AGE = 3600 * 25
else:
    VENUELESS_MULTIFACTOR_REQUIRE = (
        os.environ.get(
            "VENUELESS_MULTIFACTOR_REQUIRE",
            str(config.getboolean("venueless", "multifactor_require", fallback=False)),
        )
        == "True"
    )
    OIDC_RP_CLIENT_ID = None
    INSTALLED_APPS.append("multifactor")
    MULTIFACTOR = {
        "LOGIN_CALLBACK": False,  # False, or dotted import path to function to process after successful authentication
        "RECHECK": True,  # Invalidate previous authorisations at random intervals
        "RECHECK_MIN": 3600 * 24,  # No recheks before this many days
        "RECHECK_MAX": 3600 * 24 * 7,  # But within this many days
        "FIDO_SERVER_ID": urlparse(SITE_URL).hostname,  # Server ID for FIDO request
        "FIDO_SERVER_NAME": "Venueless",  # Human-readable name for FIDO request
        "TOKEN_ISSUER_NAME": "Venueless",  # TOTP token issuing name (to be shown in authenticator)
        "U2F_APPID": SITE_URL,  # U2F request issuer
        "FACTORS": ["FIDO2"],
        "FALLBACKS": {},
    }
