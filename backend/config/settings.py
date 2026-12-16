import json
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env")
env = os.environ
# Only event participants may receive internal notices.
INBOX_RULES = json.loads(env.get("LIFTON_INBOX_RULES", "{}"))
if not isinstance(INBOX_RULES, dict) or any(
    not isinstance(rule, dict)
    or not set(rule) <= {"template", "copy_actor"}
    or not isinstance(rule.get("copy_actor", False), bool)
    or not isinstance(rule.get("template", ""), str)
    or len(rule.get("template", "")) > 300
    for rule in INBOX_RULES.values()
):
    raise ValueError("Invalid internal notification rules")
SECRET_KEY = env["SECRET_KEY"]
DEVELOPMENT = env.get("DEVELOPMENT") == "1"
REVIEW = DEVELOPMENT and env.get("POSTGRES_DB") == "lifton_phase1b_review"
SALES_REVIEW = DEVELOPMENT and env.get("POSTGRES_DB") == "lifton_phase1c_review"
RM_REVIEW = DEVELOPMENT and env.get("POSTGRES_DB") in (
    "lifton_phase1d_review",
    "lifton_phase1d_browser",
)
if RM_REVIEW:
    SESSION_COOKIE_NAME = "lifton_rm_session"
    CSRF_COOKIE_NAME = "lifton_rm_csrf"
RM_WORK_TYPES = tuple(
    dict.fromkeys(
        value.strip()
        for value in env.get(
            "RM_WORK_TYPES", "Repair,Modernization,Repair and Modernization"
        ).split(",")
        if value.strip()
    )
)
RM_SAFETY_NOTICE = env.get(
    "RM_SAFETY_NOTICE",
    "Safety checklist and certification criteria await approval. Record findings only.",
)
INSTALL_REVIEW = DEVELOPMENT and env.get("POSTGRES_DB") in (
    "lifton_phase1e_review",
    "lifton_phase1e_browser",
)
INSTALL_NOTICE = env.get(
    "INSTALL_NOTICE",
    "OD-01 activities and safety criteria await confirmation. No release or final approval.",
)
if INSTALL_REVIEW:
    SESSION_COOKIE_NAME = "lifton_install_session"
    CSRF_COOKIE_NAME = "lifton_install_csrf"
SECTION1 = DEVELOPMENT and env.get("POSTGRES_DB") in (
    "lifton_section1_review",
    "lifton_section1_browser",
)
FINAL_REVIEW = DEVELOPMENT and env.get("POSTGRES_DB") in (
    "lifton_final_review",
    "lifton_final_browser",
)
SECTION1 = SECTION1 or FINAL_REVIEW
if SECTION1:
    SESSION_COOKIE_NAME = "lifton_s1_session"
    CSRF_COOKIE_NAME = "lifton_s1_csrf"
if FINAL_REVIEW:
    SESSION_COOKIE_NAME = "lifton_final_session"
    CSRF_COOKIE_NAME = "lifton_final_csrf"
if SALES_REVIEW:
    SESSION_COOKIE_NAME = "lifton_sales_session"
    CSRF_COOKIE_NAME = "lifton_sales_csrf"
if REVIEW:
    SESSION_COOKIE_NAME = "lifton_review_session"
    CSRF_COOKIE_NAME = "lifton_review_csrf"
DEBUG = False
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "testserver"]
WEB_URL = env.get("WEB_URL", "http://localhost:5173")
CSRF_TRUSTED_ORIGINS = [WEB_URL]
ROOT_URLCONF = "config.urls"
INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "rest_framework",
    "modules.employees",
    "modules.sales",
    "modules.modernization",
    "modules.installation",
    "modules.core",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": env["POSTGRES_DB"],
        "USER": env["POSTGRES_USER"],
        "PASSWORD": env["POSTGRES_PASSWORD"],
        "HOST": env["POSTGRES_HOST"],
        "PORT": env["POSTGRES_PORT"],
    }
}
AUTH_USER_MODEL = "employees.Employee"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
PASSWORD_HASHERS = ["django.contrib.auth.hashers.Argon2PasswordHasher"]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation." + v}
    for v in [
        "MinimumLengthValidator",
        "CommonPasswordValidator",
        "UserAttributeSimilarityValidator",
        "NumericPasswordValidator",
    ]
]
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = not DEVELOPMENT
SESSION_COOKIE_AGE = 28800
PASSWORD_RESET_TIMEOUT = 1800
EMAIL_BACKEND = (
    "django.core.mail.backends.console.EmailBackend"
    if DEVELOPMENT
    else "django.core.mail.backends.smtp.EmailBackend"
)
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication"
    ],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_THROTTLE_RATES": {"anon": "12/min"},
}
OPEN_DECISIONS = {f"OD-{i:02}": env.get(f"OD_{i:02}") for i in range(1, 8)}
