"""
Gas Billing Management System — Django Settings
"""
import os
from pathlib import Path
from datetime import timedelta
from celery.schedules import crontab
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = os.getenv('SECRET_KEY', 'django-insecure-change-this-in-production-min-50-chars')
DEBUG = os.getenv('DEBUG', 'True') == 'True'

ALLOWED_HOSTS = os.getenv('ALLOWED_HOSTS', 'localhost,127.0.0.1').split(',')

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    # Third-party
    'rest_framework',
    'rest_framework_simplejwt',
    'rest_framework_simplejwt.token_blacklist',
    'corsheaders',
    'django_filters',
    # Local apps
    'apps.authentication',
    'apps.projects',
    'apps.buildings',
    'apps.units',
    'apps.meters',
    'apps.billing',
    'apps.payments',
    'apps.reports',
    'apps.audit',
    'apps.portal',
    'apps.backups',
    'apps.messaging',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'corsheaders.middleware.CorsMiddleware',
    'apps.backups.restore.RestoreMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'gas_billing.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'gas_billing.wsgi.application'

DATABASES = {
    'default': {
        'ENGINE':   'django.db.backends.postgresql',
        'NAME':     os.getenv('DB_NAME',     'gas_billing_db'),
        'USER':     os.getenv('DB_USER',     'postgres'),
        'PASSWORD': os.getenv('DB_PASSWORD', 'postgres'),
        'HOST':     os.getenv('DB_HOST',     'localhost'),
        'PORT':     os.getenv('DB_PORT',     '5432'),
        'ATOMIC_REQUESTS': True,
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

AUTH_USER_MODEL = 'authentication.StaffUser'

LANGUAGE_CODE = 'en-us'
TIME_ZONE     = 'Asia/Dhaka'
USE_I18N = True
USE_TZ   = True

STATIC_URL  = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
STATICFILES_STORAGE = 'whitenoise.storage.CompressedManifestStaticFilesStorage'
# Source directory for project-level static assets not tied to a specific
# app — currently just the DECO/DTEL branding logos used in the invoice
# PDF (apps.portal.views.PortalInvoicePDFView). `collectstatic` will pick
# these up into STATIC_ROOT for whitenoise; the PDF generator reads the
# file directly off disk here rather than through a URL.
STATICFILES_DIRS = [BASE_DIR / 'static']

MEDIA_URL  = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# ── REST Framework ────────────────────────────────────────────────────────────
REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': (
        'rest_framework_simplejwt.authentication.JWTAuthentication',
    ),
    'DEFAULT_PERMISSION_CLASSES': (
        'rest_framework.permissions.IsAuthenticated',
    ),
    'DEFAULT_FILTER_BACKENDS': [
        'django_filters.rest_framework.DjangoFilterBackend',
        'rest_framework.filters.SearchFilter',
        'rest_framework.filters.OrderingFilter',
    ],
    'DEFAULT_PAGINATION_CLASS': 'core.pagination.StandardPagination',
    'PAGE_SIZE': 20,
    'EXCEPTION_HANDLER': 'core.exceptions.custom_exception_handler',
    'DEFAULT_RENDERER_CLASSES': [
        'rest_framework.renderers.JSONRenderer',
    ],
}

# ── JWT ───────────────────────────────────────────────────────────────────────
SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME':  timedelta(hours=8),
    'REFRESH_TOKEN_LIFETIME': timedelta(days=7),
    'ROTATE_REFRESH_TOKENS':  True,
    'BLACKLIST_AFTER_ROTATION': True,
    'AUTH_HEADER_TYPES': ('Bearer',),
}

# ── CORS ──────────────────────────────────────────────────────────────────────
CORS_ALLOWED_ORIGINS = os.getenv(
    "CORS_ALLOWED_ORIGINS",
    ",".join([
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://192.168.0.100:5173",
        "https://billing.deco.com.bd",
    ]),
).split(",")
CORS_ALLOW_CREDENTIALS = True

# ── CSRF ──────────────────────────────────────────────────────────────────────
CSRF_TRUSTED_ORIGINS = os.getenv(
    "CSRF_TRUSTED_ORIGINS",
    ",".join([
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://192.168.0.100:5173",
        "https://billing.deco.com.bd",
        "https://billing-api.deco.com.bd",
    ]),
).split(",")

# ── OTP ───────────────────────────────────────────────────────────────────────
OTP_EXPIRY_MINUTES = 5
OTP_LENGTH = 6

# ── Frontend / Backend public URLs ────────────────────────────────────────────
# Used to build the bKash checkout callback URL and the post-payment
# redirect target — must be the real, publicly reachable HTTPS origins
# (bKash's servers hit BACKEND_URL directly; the browser is sent to
# FRONTEND_URL after checkout completes).
FRONTEND_URL = os.getenv('FRONTEND_URL', 'https://billing.deco.com.bd')
BACKEND_URL  = os.getenv('BACKEND_URL', 'https://billing-api.deco.com.bd')

# ── Payment Gateways ──────────────────────────────────────────────────────────
# BKASH_BASE_URL now reads from env so switching sandbox → live later is a
# .env change only, no code deploy. Default matches the V2 (Non-Beta)
# sandbox host that bkash_client.py targets — but ALWAYS set this
# explicitly per environment in .env rather than relying on this default;
# a missing/wrong value here means every bKash call fails against
# endpoints that don't exist, which looks nothing like a sandbox/live
# mix-up and can be confusing to debug.
BKASH_BASE_URL   = os.getenv('BKASH_BASE_URL', 'https://tokenized.sandbox.bka.sh/v2')
BKASH_APP_KEY    = os.getenv('BKASH_APP_KEY', '')
BKASH_APP_SECRET = os.getenv('BKASH_APP_SECRET', '')
BKASH_USERNAME   = os.getenv('BKASH_USERNAME', '')
BKASH_PASSWORD   = os.getenv('BKASH_PASSWORD', '')

SSLCOMMERZ_STORE_ID   = os.getenv('SSLCOMMERZ_STORE_ID', '')
SSLCOMMERZ_STORE_PASS = os.getenv('SSLCOMMERZ_STORE_PASS', '')
SSLCOMMERZ_BASE_URL   = 'https://sandbox.sslcommerz.com'

# ── SMS (bdbulksms.com) ───────────────────────────────────────────────────────
# API token from the bdbulksms.com panel. Set it ONLY in the server's .env
# (BDBULKSMS_TOKEN=...) — never in code, never in git. Everything else about
# SMS (on/off, reminder days, templates) is managed from the Messaging page.
BDBULKSMS_TOKEN = os.getenv('BDBULKSMS_TOKEN', '')

# ── Redis / Celery ────────────────────────────────────────────────────────────
REDIS_URL = os.getenv('REDIS_URL', 'redis://localhost:6379/0')
CELERY_BROKER_URL    = REDIS_URL
CELERY_RESULT_BACKEND = REDIS_URL

CELERY_BEAT_SCHEDULE = {
    'daily-bill-reminders': {
        'task': 'apps.portal.tasks.send_daily_bill_reminders',
        'schedule': crontab(hour=9, minute=0),  # once daily; task itself checks day==5/10
    },
    'nightly-backup': {
        'task': 'apps.backups.tasks.run_scheduled_backup',
        'schedule': crontab(hour=2, minute=0),  # once daily, low-traffic hour
    },
    # SMS payment reminders. Runs hourly; the task itself checks the
    # admin-set reminder days + send hour (Messaging -> Settings) and
    # de-duplicates, so re-running is always safe.
    'sms-scheduled-reminders': {
        'task': 'apps.messaging.tasks.run_scheduled_reminders',
        'schedule': crontab(minute=5),
    },
}

# ── Logging ───────────────────────────────────────────────────────────────────
LOGS_DIR = BASE_DIR / 'logs'
LOGS_DIR.mkdir(exist_ok=True)

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'verbose': {
            'format': '{levelname} {asctime} {module} {message}',
            'style': '{',
        },
    },
    'handlers': {
        'file': {
            'level': 'WARNING',
            'class': 'logging.FileHandler',
            'filename': LOGS_DIR / 'django.log',
            'formatter': 'verbose',
        },
        'console': {
            'class': 'logging.StreamHandler',
            'formatter': 'verbose',
        },
    },
    'loggers': {
        'django': {
            'handlers': ['console', 'file'],
            'level': 'WARNING',
            'propagate': True,
        },
        # bKash calls are worth their own logger — Create/Execute failures
        # and token re-grants land here instead of getting lost in the
        # general 'django' logger's WARNING-level noise floor.
        'bkash': {
            'handlers': ['console', 'file'],
            'level': 'INFO',
            'propagate': False,
        },
        'apps.messaging': {
            'handlers': ['console', 'file'],
            'level': 'INFO',
            'propagate': False,
        },
    },
}

# ── Production Security ───────────────────────────────────────────────────────
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

if not DEBUG:
    SECURE_SSL_REDIRECT = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True

    SECURE_CONTENT_TYPE_NOSNIFF = True
    SECURE_BROWSER_XSS_FILTER = True