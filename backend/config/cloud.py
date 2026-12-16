"""Explicit, single-origin deployment profile. No local database fallback."""

import os
import re
from pathlib import Path

import dj_database_url
from django.core.exceptions import ImproperlyConfigured

env = os.environ
env["DEVELOPMENT"] = "0"
env["PYTHON_DOTENV_DISABLED"] = "1"
for key in (
    "POSTGRES_DB",
    "POSTGRES_USER",
    "POSTGRES_PASSWORD",
    "POSTGRES_HOST",
    "POSTGRES_PORT",
):
    env.setdefault(key, "")

from .settings import *  # noqa: F403,E402

host = env["RENDER_EXTERNAL_HOSTNAME"].lower()
if (
    not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,61}\.onrender\.com", host)
    or len(env["SECRET_KEY"]) < 50
):
    raise ImproperlyConfigured("HTTPS review hostname or secret missing")
ALLOWED_HOSTS = [host]
WEB_URL = "https://" + host
CSRF_TRUSTED_ORIGINS = [WEB_URL]
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = True
SECURE_REDIRECT_EXEMPT = [r"^healthz$"]
SECURE_HSTS_SECONDS = 86400
SECURE_REFERRER_POLICY = "same-origin"
SESSION_COOKIE_NAME = "__Host-lifton-session"
CSRF_COOKIE_NAME = "__Host-lifton-csrf"
SESSION_COOKIE_HTTPONLY = CSRF_COOKIE_HTTPONLY = True
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = True
SESSION_COOKIE_SAMESITE = CSRF_COOKIE_SAMESITE = "Lax"
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
DEBUG = False
FINAL_REVIEW = SECTION1 = True
CLOUD_REVIEW = True
ROOT_URLCONF = "config.cloud_urls"
EMAIL_BACKEND = "django.core.mail.backends.dummy.EmailBackend"
db = dj_database_url.parse(env["DATABASE_URL"], conn_max_age=0)
if env.get("LIFTON_REHEARSAL") == "1" and not env.get("RENDER"):
    if db["HOST"] != "127.0.0.1" or db["NAME"] not in (
        "lifton_cloud_rehearsal",
        "lifton_cloud_checks",
    ):
        raise ImproperlyConfigured("Use only the isolated rehearsal databases")
else:
    if (
        not db["HOST"].endswith(".neon.tech")
        or db["NAME"] != "lifton_review"
        or db["ENGINE"] != "django.db.backends.postgresql"
    ):
        raise ImproperlyConfigured("Dedicated review database required")
    db["OPTIONS"] = {
        "sslmode": "verify-full",
        "sslrootcert": "/etc/ssl/certs/ca-certificates.crt",
        "connect_timeout": 15,
        "channel_binding": "require",
    }
DATABASES = {"default": db}
WEB_ROOT = Path(__file__).resolve().parents[2] / "apps/web/dist"
WHITENOISE_ROOT = str(WEB_ROOT)
WHITENOISE_INDEX_FILE = True
WHITENOISE_MAX_AGE = 0
MIDDLEWARE = ["config.review_headers.ReviewHeaders", *MIDDLEWARE]  # noqa: F405
MIDDLEWARE.insert(2, "whitenoise.middleware.WhiteNoiseMiddleware")
DATA_UPLOAD_MAX_MEMORY_SIZE = 12 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 512 * 1024
