from .base import *
from decouple import config

SECRET_KEY = config('SECRET_KEY')
DEBUG = True
ALLOWED_HOSTS = ['localhost', '127.0.0.1']

# Camada EM MEMORIA de propósito. O Redis não roda na máquina de
# desenvolvimento (ver CLAUDE.md).
#
# O que isso significa na prática: o "mural" que uma conexão WebSocket usa para
# avisar as outras vive numa variável Python, dentro do processo. Funciona com o
# runserver, que é processo único. NÃO serve para produção, onde rodam vários
# processos e cada um teria seu próprio mural — o host conectado no processo A
# não veria a mensagem escrita pelo processo B.
#
# Por isso production.py mantém RedisChannelLayer. Consequência a ter em mente:
# um erro de configuração do Redis só apareceria no primeiro deploy, já que ele
# não está no caminho durante o desenvolvimento.
#
# Conferir a qualquer momento com: python manage.py checar_canal
CHANNEL_LAYERS = {
    'default': {
        'BACKEND': 'channels.layers.InMemoryChannelLayer',
    },
}

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': config('DB_NAME'),
        'USER': config('DB_USER'),
        'PASSWORD': config('DB_PASSWORD'),
        'HOST': config('DB_HOST', default='localhost'),
        'PORT': config('DB_PORT', default='5432'),
    }
}
