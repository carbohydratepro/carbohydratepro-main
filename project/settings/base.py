"""
Django base settings - 全環境共通の設定。

環境固有の設定は development.py / production.py / test.py で上書きすること。
"""

import os
from pathlib import Path

import environ

# project/settings/ の3階層上がプロジェクトルート
BASE_DIR = Path(__file__).resolve().parent.parent.parent

# 環境変数読み込み
env = environ.Env()
env.read_env(os.path.join(BASE_DIR, 'secret.env'))

SECRET_KEY = env('SECRET_KEY')
WORKSPACE_IMPORT_ENABLED = env.bool('WORKSPACE_IMPORT_ENABLED', default=False)
ALLOWED_HOSTS = env.list('ALLOWED_HOSTS')

# Application definition

INSTALLED_APPS = [
    'corsheaders',
    'auth_app.apps.AuthAppConfig',  # Django管理サイトより前に配置
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.humanize',  # 数値のカンマ区切り表示用
    'django.contrib.sitemaps',  # サイトマップ
    'app',
]

# サイトのドメイン・プロトコル（本番環境は production.py で上書き）
SITE_DOMAIN = env('SITE_DOMAIN', default='localhost')
SITE_PROTOCOL = env('SITE_PROTOCOL', default='http')

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'auth_app.middleware.PrivatePageCacheMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'corsheaders.middleware.CorsMiddleware',
    'project.middleware.MaintenanceModeMiddleware',    # メンテナンスモード
    'project.middleware.AdminSecurityMiddleware',      # 管理サイトセキュリティ
    'auth_app.middleware.EmailVerificationMiddleware',  # メール認証チェック
    'auth_app.device_security.DeviceMiddleware',
    'app.middleware.ActivityTrackingMiddleware',        # アクティビティトラッキング
]

# メンテナンスモード（True にするとメンテナンスページを表示）
MAINTENANCE_MODE = env.bool('MAINTENANCE_MODE', default=False)

ROOT_URLCONF = 'project.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [
            os.path.join(BASE_DIR, 'templates'),
            os.path.join(BASE_DIR, 'auth_app', 'templates'),
        ],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'auth_app.context_processors.account_switcher',
            ],
        },
    },
]

WSGI_APPLICATION = 'project.wsgi.application'


# Database
# https://docs.djangoproject.com/en/5.2/ref/settings/#databases

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': env('DB_NAME'),
        'USER': env('DB_USER'),
        'PASSWORD': env('DB_PASS'),
        'HOST': env('DB_HOST'),
        'PORT': env('DB_PORT'),
    }
}


# Password validation
# https://docs.djangoproject.com/en/5.2/ref/settings/#auth-password-validators

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]


# Internationalization
# https://docs.djangoproject.com/en/5.2/topics/i18n/

LANGUAGE_CODE = 'ja'

TIME_ZONE = 'Asia/Tokyo'

USE_I18N = True

USE_TZ = True

# 数値の三桁区切り表示を有効化
USE_THOUSAND_SEPARATOR = True
THOUSAND_SEPARATOR = ','
NUMBER_GROUPING = 3


# Static files (CSS, JavaScript, Images)
# https://docs.djangoproject.com/en/5.2/howto/static-files/

STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / "static_root"
STATICFILES_DIRS = [
    BASE_DIR / "static",
]
MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'
APP_LOG_DIR = Path(env('APP_LOG_DIR', default=str(BASE_DIR)))
ACCOUNT_AVATAR_MAX_SIZE = 2 * 1024 * 1024
STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": "project.storage.ManifestStaticFilesStorageLax",
    },
}

# Default primary key field type
# https://docs.djangoproject.com/en/5.2/ref/settings/#default-auto-field

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

LOGIN_REDIRECT_URL = '/carbohydratepro/home/'
LOGIN_URL = '/login/'
LOGOUT_REDIRECT_URL = '/login/'

AUTH_USER_MODEL = 'auth_app.CustomUser'

# ログイン失敗による一時ロック（ウィンドウ内の失敗が閾値に達すると認証を拒否）
LOGIN_LOCKOUT_THRESHOLD = env.int('LOGIN_LOCKOUT_THRESHOLD', default=5)
LOGIN_LOCKOUT_WINDOW_MINUTES = env.int('LOGIN_LOCKOUT_WINDOW_MINUTES', default=15)
PASSWORD_RESET_EMAIL_COOLDOWN_SECONDS = env.int(
    'PASSWORD_RESET_EMAIL_COOLDOWN_SECONDS',
    default=60,
)
EMAIL_VERIFICATION_COOLDOWN_SECONDS = env.int(
    'EMAIL_VERIFICATION_COOLDOWN_SECONDS',
    default=60,
)

SITE_NAME = env('SITE_NAME', default='carbohydratepro')

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'verbose': {
            'format': '{levelname} {asctime} {module} {process:d} {thread:d} {message}',
            'style': '{',
        },
        'simple': {
            'format': '{levelname} {asctime} {message}',
            'style': '{',
        },
    },
    'filters': {
        'planned_maintenance': {'()': 'project.logging_filters.PlannedMaintenanceFilter'},
    },
    'handlers': {
        'file': {
            'level': 'INFO',
            'class': 'logging.handlers.RotatingFileHandler',
            'filters': ['planned_maintenance'],
            'filename': APP_LOG_DIR / 'django_debug.log',
            'maxBytes': 10 * 1024 * 1024,  # 10MB
            'backupCount': 5,
            'formatter': 'verbose',
        },
        'security_file': {
            'level': 'WARNING',
            'class': 'logging.handlers.RotatingFileHandler',
            'filename': APP_LOG_DIR / 'security.log',
            'maxBytes': 10 * 1024 * 1024,  # 10MB
            'backupCount': 5,
            'formatter': 'verbose',
        },
        'console': {
            'level': 'INFO',
            'class': 'logging.StreamHandler',
            'formatter': 'simple',
        },
    },
    'loggers': {
        'django': {
            'handlers': ['file'],
            'level': 'INFO',
            'propagate': True,
        },
        'project.middleware': {
            'handlers': ['security_file', 'console'],
            'level': 'INFO',
            'propagate': False,
        },
        'django.security': {
            'handlers': ['security_file'],
            'level': 'WARNING',
            'propagate': False,
        },
        'security': {
            'handlers': ['security_file', 'console'],
            'level': 'WARNING',
            'propagate': False,
        },
        'django.core.mail': {
            'handlers': ['file', 'console'],
            'level': 'DEBUG',
            'propagate': False,
        },
    },
}

CORS_ALLOWED_ORIGINS = [
    "https://carbohydratepro.com",
]

# メール設定（パスワードリセット・メール認証用）
EMAIL_BACKEND = 'django.core.mail.backends.smtp.EmailBackend'
EMAIL_HOST = env('EMAIL_HOST', default='smtp.gmail.com')
EMAIL_HOST_USER = env('EMAIL_HOST_USER', default='no-reply@gmail.com')
EMAIL_HOST_PASSWORD = env('EMAIL_HOST_PASSWORD', default='')
EMAIL_PORT = env.int('EMAIL_PORT', default=587)
EMAIL_USE_TLS = env.bool('EMAIL_USE_TLS', default=True)
EMAIL_USE_SSL = False  # TLS と SSL は併用しない
DEFAULT_FROM_EMAIL = env('EMAIL_HOST_USER', default='no-reply@gmail.com')

# セキュリティアラート送信先メールアドレス
SECURITY_ALERT_EMAIL = env('SECURITY_ALERT_EMAIL', default='carbohydratepro@gmail.com')
# お問い合わせ通知を管理者に加えて送る開発用アドレス（カンマ区切り。未設定なら管理者のみ）
CONTACT_NOTIFICATION_EXTRA_EMAILS = env.list('CONTACT_NOTIFICATION_EXTRA_EMAILS', default=[])

# セキュリティアラート設定
SEND_INSTANT_SECURITY_EMAIL = env.bool('SEND_INSTANT_SECURITY_EMAIL', default=False)
SEND_PERIODIC_SECURITY_EMAIL = env.bool('SEND_PERIODIC_SECURITY_EMAIL', default=True)
SECURITY_REPORT_MAX_DETAILS = env.int('SECURITY_REPORT_MAX_DETAILS', default=20)

# 速報はcronで2分ごとにまとめる。既存のログイン直送とは別の設定。
SEND_URGENT_SECURITY_EMAIL = env.bool('SEND_URGENT_SECURITY_EMAIL', default=False)
SECURITY_ALERT_COOLDOWN_MINUTES = 60
SECURITY_HOST_MONITOR_ENABLED = env.bool('SECURITY_HOST_MONITOR_ENABLED', default=False)
SECURITY_HOST_MONITOR_DIR = env('SECURITY_HOST_MONITOR_DIR', default='/var/lib/carbohydratepro-monitor')
SECURITY_EVENT_RETENTION_DAYS = 90
