"""
Django settings for the StickForStats v1.0 Production project.
"""

import os
import secrets
import sys
from datetime import timedelta
from pathlib import Path
from .env_settings import get_database_config, get_platform_config, get_s3_config

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = os.environ.get("DJANGO_DEBUG", "False") == "True"

# Are we running the test suite? True for `manage.py test` and pytest. Used to
# disable request rate limiting during tests so the throttle does not 429 the
# rapid-fire test client (which otherwise produces ~78 spurious API-suite
# failures — these are NOT real endpoint bugs), and to relax the production
# config guards below.
TESTING = ("test" in sys.argv) or ("pytest" in sys.modules) or bool(os.environ.get("PYTEST_CURRENT_TEST"))

# SECURITY WARNING: keep the secret key used in production secret!
# In production a real DJANGO_SECRET_KEY MUST be set: a random per-process
# fallback would silently invalidate sessions, password-reset tokens, and signed
# cookies on every restart / across workers (audit 2026-05-31, beta checklist §2).
# We fail closed only when actually SERVING requests (runserver / gunicorn /
# uvicorn via wsgi/asgi), so that build/admin commands (migrate, collectstatic,
# check, makemigrations) and tests still run with an ephemeral key when no key is
# configured.
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY")
if not SECRET_KEY:
    _serving = ("runserver" in sys.argv) or any(
        m in sys.modules for m in ("gunicorn", "uvicorn", "daphne")
    )
    if _serving and not DEBUG and not TESTING:
        from django.core.exceptions import ImproperlyConfigured

        raise ImproperlyConfigured(
            "DJANGO_SECRET_KEY must be set when serving in production (DEBUG=False). "
            "Generate one and set it in the environment / .env."
        )
    SECRET_KEY = secrets.token_urlsafe(50)  # ephemeral key for dev / test / build-time commands

# Allowed hosts — set DJANGO_ALLOWED_HOSTS in production (e.g., "yourdomain.com").
# 'testserver' (the Django test client host) is included only in DEBUG/TESTING so
# it never ships as a production default.
_default_hosts = "localhost,127.0.0.1,testserver" if (DEBUG or TESTING) else "localhost,127.0.0.1"
ALLOWED_HOSTS = [h.strip() for h in os.environ.get("DJANGO_ALLOWED_HOSTS", _default_hosts).split(",") if h.strip()]

# Application definition
INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Third party apps
    "rest_framework",
    "rest_framework.authtoken",
    "rest_framework_simplejwt",
    "rest_framework_simplejwt.token_blacklist",
    "corsheaders",
    "channels",
    "django_celery_beat",  # DB-backed periodic task scheduler (celery-beat DatabaseScheduler)
    # StickForStats apps - Core
    "core.apps.CoreConfig",
    "authentication",
    # StickForStats apps - Statistical Modules
    # Note: Some apps have import issues - enable carefully and run migrations
    "confidence_intervals.apps.ConfidenceIntervalsConfig",  # Re-enabled
    "probability_distributions.apps.ProbabilityDistributionsConfig",
    "sqc_analysis.apps.SQCAnalysisConfig",  # ENABLED for backend integration
    "doe_analysis.apps.DOEAnalysisConfig",
    "pca_analysis.apps.PCAAnalysisConfig",
]

MIDDLEWARE = [
    "django.middleware.gzip.GZipMiddleware",
    "django.middleware.security.SecurityMiddleware",
    # Security headers (CSP, Permissions-Policy, Referrer-Policy) — production only
    "core.middleware.SecurityHeadersMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    # Request logging with correlation IDs (after auth, before rate limiting)
    "core.middleware.RequestLoggingMiddleware",
    # Rate limiting (API key limits + IP-based fallback)
    "core.middleware.RateLimitMiddleware",
    # Guardian Design Contract Compliance Middleware
    # Ensures all statistical API responses include assumption context
    "core.middleware.GuardianComplianceMiddleware",
    # A request that still names Expert Mode is answered as any other, with one line on it
    "core.middleware.RetiredModeMiddleware",
    # Platform: Tenant context resolution (org from header/API key)
    "core.middleware.TenantContextMiddleware",
    # Platform: Usage metering (records API calls)
    "core.middleware.UsageMeteringMiddleware",
]

ROOT_URLCONF = "stickforstats.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "stickforstats.wsgi.application"

# ASGI application (Django Channels / WebSocket support)
ASGI_APPLICATION = "stickforstats.asgi.application"

# Database — supports DATABASE_URL env var, falls back to SQLite
DATABASES = {"default": get_database_config(BASE_DIR)}

# Password validation
AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]

# Internationalization
LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

# Static files (CSS, JavaScript, Images)
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "static"
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

# WhiteNoise compressed + forever-cacheable static files
STORAGES = {
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage",
    },
}

# Default primary key field type
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# REST Framework settings
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework_simplejwt.authentication.JWTAuthentication",
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 50,
    "DEFAULT_RENDERER_CLASSES": [
        "rest_framework.renderers.JSONRenderer",
        "rest_framework.renderers.BrowsableAPIRenderer" if DEBUG else "rest_framework.renderers.JSONRenderer",
    ],
}

# JWT Authentication settings
SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=15),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "UPDATE_LAST_LOGIN": True,
    "AUTH_HEADER_TYPES": ("Bearer",),
    "AUTH_TOKEN_CLASSES": ("rest_framework_simplejwt.tokens.AccessToken",),
}

# Manuscript verification API access (api/v1/verify_views).
# The site is public (there is no longer a Basic-Auth gate at the reverse proxy), and
# the /verify/* endpoints are open by default so the verifier needs no account. Set
# VERIFY_REQUIRE_AUTH=True to require an authenticated user — a config flip, no code
# change. The endpoints are rate-limited regardless (per-IP for anon, per-user for
# authenticated).
VERIFY_REQUIRE_AUTH = os.environ.get("VERIFY_REQUIRE_AUTH", "false").lower() == "true"

# CORS settings
CORS_ALLOW_ALL_ORIGINS = DEBUG  # Allow all origins in development
_cors_env = os.environ.get("CORS_ALLOWED_ORIGINS", "")
CORS_ALLOWED_ORIGINS = (
    [o.strip() for o in _cors_env.split(",") if o.strip()]
    if _cors_env
    else ["http://localhost:3000", "http://127.0.0.1:3000", "http://localhost:3001", "http://127.0.0.1:3001"]
)
CORS_ALLOW_CREDENTIALS = True

# CSRF trusted origins — Django 4+ requires these for cross-origin POST over HTTPS behind a
# TLS-terminating proxy. Defaults to the configured https CORS origins; override via env.
_csrf_env = os.environ.get("CSRF_TRUSTED_ORIGINS", "")
CSRF_TRUSTED_ORIGINS = (
    [o.strip() for o in _csrf_env.split(",") if o.strip()]
    if _csrf_env
    else [o for o in CORS_ALLOWED_ORIGINS if o.startswith("https://")]
)
CORS_ALLOW_METHODS = [
    "DELETE",
    "GET",
    "OPTIONS",
    "PATCH",
    "POST",
    "PUT",
]
CORS_ALLOW_HEADERS = [
    "accept",
    "accept-encoding",
    "authorization",
    "content-type",
    "dnt",
    "origin",
    "user-agent",
    "x-csrftoken",
    "x-requested-with",
    "x-request-id",  # Added to allow the X-Request-ID header from frontend
]

# Cache settings
# Try Redis first, fallback to local memory if Redis is unavailable
REDIS_URL = os.environ.get("REDIS_URL", "redis://127.0.0.1:6379/1")
try:
    import redis as _redis_module

    # socket_*_timeout are REQUIRED here: this ping runs at module-import time, so
    # without them an unreachable-but-not-refused Redis (firewalled host, dead
    # remote, half-open socket) blocks the connect/recv syscall indefinitely and
    # hangs Django startup -- the except below cannot fire because nothing is
    # raised. With the timeouts, redis raises TimeoutError/ConnectionError (both
    # subclass Exception) and we fall through cleanly to LocMemCache.
    _redis_client = _redis_module.StrictRedis.from_url(
        REDIS_URL, socket_connect_timeout=0.5, socket_timeout=0.5
    )
    _redis_client.ping()
    REDIS_AVAILABLE = True
except Exception:
    REDIS_AVAILABLE = False
    print("WARNING: Redis not available, using local memory cache")

if REDIS_AVAILABLE:
    CACHES = {
        "default": {
            "BACKEND": "django_redis.cache.RedisCache",
            "LOCATION": REDIS_URL,
            "OPTIONS": {
                "CLIENT_CLASS": "django_redis.client.DefaultClient",
                "CONNECTION_POOL_CLASS": "redis.BlockingConnectionPool",
                "CONNECTION_POOL_CLASS_KWARGS": {
                    "max_connections": 50,
                    "timeout": 20,
                },
                "MAX_CONNECTIONS": 1000,
                "PICKLE_VERSION": -1,
            },
            "KEY_PREFIX": "stickforstats",
            "TIMEOUT": 3600,  # 1 hour default timeout
        }
    }
else:
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": "unique-snowflake",
            "OPTIONS": {
                "MAX_ENTRIES": 1000,
            },
        }
    }

# Session settings
SESSION_ENGINE = "django.contrib.sessions.backends.db"

# Logging configuration
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "verbose": {
            "format": "{levelname} {asctime} {module} {process:d} {thread:d} {message}",
            "style": "{",
        },
        "simple": {
            "format": "{levelname} {message}",
            "style": "{",
        },
        "json": {
            "()": "core.logging.JsonFormatter",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "json" if not DEBUG else "verbose",
        },
    },
    "root": {
        "handlers": ["console"],
        "level": os.environ.get("DJANGO_LOG_LEVEL", "INFO"),
    },
    "loggers": {
        "django": {
            "handlers": ["console"],
            "level": os.environ.get("DJANGO_LOG_LEVEL", "INFO"),
            "propagate": False,
        },
        "stickforstats": {
            "handlers": ["console"],
            "level": "DEBUG" if DEBUG else "INFO",
            "propagate": False,
        },
    },
}

# =============================================================================
# GUARDIAN MIDDLEWARE CONFIGURATION
# =============================================================================
# Enforces the Design Contract requirement:
# "No statistical result may exist without an explicit, traceable assumption context."
#
# Configuration options:
# - ENABLED: Turn middleware on/off (default: True)
# - STRICT_MODE: Block non-compliant responses (default: False for development)
# - LOG_LEVEL: Logging severity for violations (WARNING, ERROR, INFO)
# - STATISTICAL_ENDPOINTS: URL patterns to monitor

GUARDIAN_MIDDLEWARE = {
    "ENABLED": True,
    "STRICT_MODE": False,  # Set to True in production to enforce compliance
    "LOG_LEVEL": "WARNING",
    "STATISTICAL_ENDPOINTS": [
        "/api/core/test/execute/",
        "/api/core/bayesian/",
        "/api/core/correlation/",
        "/api/core/regression/",
        "/api/core/anova/",
        "/api/core/chi-square/",
        "/api/core/nonparametric/",
        "/api/core/mixed/",
        "/api/core/causal/",
        "/api/core/mediation/",
        "/api/core/did/",
    ],
}

# =============================================================================
# RATE LIMITING
# =============================================================================
# Disabled in DEBUG mode by default. Override with ENABLE_RATE_LIMITING=true env var.
# Always disabled under the test runner (TESTING) so the throttle does not 429
# the test client; tests that specifically exercise rate limiting should opt in
# with @override_settings(RATE_LIMIT_ENABLED=True).
RATE_LIMIT_ENABLED = (not TESTING) and (
    not DEBUG or os.environ.get("ENABLE_RATE_LIMITING", "false").lower() == "true"
)
RATE_LIMIT_DEFAULT_AUTHENTICATED = 600  # for a request with a session: not less than for one without. It was 60.
# One counter for each address, by the minute of the clock. A visitor of the web interface is
# counted against this limit whether signed in or not: the interface signs in with a token, and
# the limiter runs before the token is read. Everybody behind one address shares the counter, so
# the limit has to hold a room of people at one address, not one visitor. It was 20.
RATE_LIMIT_DEFAULT_ANONYMOUS = 600      # requests per minute for one address

# =============================================================================
# UPLOAD / REQUEST SIZE LIMITS  (DoS protection on public endpoints — beta §3)
# =============================================================================
# Global framework-level ceilings (defense in depth behind per-endpoint checks).
# MAX_FILE_UPLOAD_BYTES is the shared cap that the public file-upload endpoints
# (manuscript analyze/parse/claims/consistency + batch, SQS) enforce explicitly
# with a friendly error; tune via MAX_FILE_UPLOAD_MB.
MAX_FILE_UPLOAD_MB = int(os.environ.get("MAX_FILE_UPLOAD_MB", "25"))
MAX_FILE_UPLOAD_BYTES = MAX_FILE_UPLOAD_MB * 1024 * 1024

# Django: reject oversized multipart/form bodies before they are fully buffered.
# DATA_UPLOAD_MAX_MEMORY_SIZE bounds non-file form data; file uploads stream to
# temp files, so the per-endpoint .size checks are the real cap for files.
DATA_UPLOAD_MAX_MEMORY_SIZE = MAX_FILE_UPLOAD_BYTES        # bytes
FILE_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024            # 10 MB then spill to a temp file
DATA_UPLOAD_MAX_NUMBER_FIELDS = 2000

# =============================================================================
# COUNT MODELS FOR RNA-SEQ COUNTS  (core/services/genomics/count_model_jobs.py)
# =============================================================================
# A count model takes a minute or more, so it runs as a job of a worker with R, never inside a
# request. Whether this machine runs count models: off unless it is set. Where it is off, a
# request gets Guardian's design check, the design and the script, and is told that the analysis
# was not run here.
COUNT_MODELS_RUN_HERE = os.environ.get("COUNT_MODELS_RUN_HERE", "false").lower() == "true"
# The queue of its own on which the jobs wait, and the folder that the worker shares with the site.
COUNT_MODEL_QUEUE = "count_models"
COUNT_MODEL_JOBS_DIR = Path(os.environ.get("COUNT_MODEL_JOBS_DIR", BASE_DIR / "count_model_jobs"))
# The limits, each with its default.
COUNT_MODEL_JOBS_AT_A_TIME = int(os.environ.get("COUNT_MODEL_JOBS_AT_A_TIME", "1"))
COUNT_MODEL_JOBS_WAITING_AT_MOST = int(os.environ.get("COUNT_MODEL_JOBS_WAITING_AT_MOST", "5"))
COUNT_MODEL_JOB_SECONDS = int(os.environ.get("COUNT_MODEL_JOB_SECONDS", "600"))
COUNT_MODEL_UPLOAD_BYTES = int(os.environ.get("COUNT_MODEL_UPLOAD_MB", "50")) * 1024 * 1024
COUNT_MODEL_GENES_AT_MOST = int(os.environ.get("COUNT_MODEL_GENES_AT_MOST", "100000"))
COUNT_MODEL_SAMPLES_AT_MOST = int(os.environ.get("COUNT_MODEL_SAMPLES_AT_MOST", "200"))
COUNT_MODEL_JOB_KEPT_HOURS = int(os.environ.get("COUNT_MODEL_JOB_KEPT_HOURS", "24"))

# =============================================================================
# SECURITY HARDENING
# =============================================================================
# Always-on security headers (safe for both development and production)
X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True

# Production-only security settings (gated by DEBUG=False)
if not DEBUG:
    SECURE_SSL_REDIRECT = True
    # Trust the TLS-terminating reverse proxy's forwarded scheme; without this Django treats
    # proxied (http) requests as insecure and 301-redirects them forever behind nginx/HTTPS.
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    CSRF_COOKIE_SECURE = True
    SESSION_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 31536000  # 1 year
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True
    SECURE_BROWSER_XSS_FILTER = True
    SESSION_COOKIE_HTTPONLY = True
    CSRF_COOKIE_HTTPONLY = True
    SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"

# =============================================================================
# PLATFORM CONFIGURATION (Pillar 3 — Universal Platform)
# =============================================================================
_platform_config = get_platform_config()

# Tenant/billing enforcement (disabled by default for local dev)
STICKFORSTATS_TIER_ENFORCEMENT = _platform_config["TIER_ENFORCEMENT"]
STICKFORSTATS_USAGE_METERING = _platform_config["USAGE_METERING"]

# Frontend URL for OAuth/Stripe redirects
FRONTEND_URL = _platform_config["FRONTEND_URL"]

# Stripe billing integration
STRIPE_SECRET_KEY = _platform_config["STRIPE_SECRET_KEY"]
STRIPE_WEBHOOK_SECRET = _platform_config["STRIPE_WEBHOOK_SECRET"]

# S3/MinIO object storage
S3_CONFIG = get_s3_config()

# Allow X-API-Key and X-Organization headers through CORS
CORS_ALLOW_HEADERS += [
    "x-api-key",
    "x-organization",
]

# ── Celery Configuration ──────────────────────────────────
CELERY_BROKER_URL = os.environ.get("CELERY_BROKER_URL", "redis://localhost:6379/1")
CELERY_RESULT_BACKEND = os.environ.get("CELERY_RESULT_BACKEND", "redis://localhost:6379/2")
CELERY_TASK_ALWAYS_EAGER = os.environ.get("CELERY_TASK_ALWAYS_EAGER", "True").lower() == "true"  # Sync in dev
CELERY_TASK_EAGER_PROPAGATES = True

# ── Channel Layers (WebSocket backend) ───────────────────────
if REDIS_AVAILABLE:
    CHANNEL_LAYERS = {
        "default": {
            "BACKEND": "channels_redis.core.RedisChannelLayer",
            "CONFIG": {
                "hosts": [os.environ.get("REDIS_URL", "redis://127.0.0.1:6379/1")],
            },
        }
    }
else:
    CHANNEL_LAYERS = {
        "default": {
            "BACKEND": "channels.layers.InMemoryChannelLayer",
        }
    }
