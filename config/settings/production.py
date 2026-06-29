from .base import *
from decouple import config
import dj_database_url

SECRET_KEY = config('SECRET_KEY')
DEBUG = False
ALLOWED_HOSTS = config('ALLOWED_HOSTS', cast=lambda v: [s.strip() for s in v.split(',')])

# Railway injeta DATABASE_URL automaticamente ao adicionar PostgreSQL
DATABASES = {
    'default': dj_database_url.config(env='DATABASE_URL', conn_max_age=600)
}

# Railway injeta REDIS_URL automaticamente ao adicionar Redis
REDIS_URL = config('REDIS_URL')

CHANNEL_LAYERS = {
    'default': {
        'BACKEND': 'channels_redis.core.RedisChannelLayer',
        'CONFIG': {
            'hosts': [REDIS_URL],
        },
    },
}

STORAGES = {
    'staticfiles': {
        'BACKEND': 'whitenoise.storage.CompressedManifestStaticFilesStorage',
    },
}

SECURE_SSL_REDIRECT = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
