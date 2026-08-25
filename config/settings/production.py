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

# STORAGES SUBSTITUI o dicionario inteiro, nao mescla com o padrao do Django.
# Declarar so 'staticfiles' apagava o 'default', e sem ele qualquer coisa que
# toque em arquivo enviado — Quiz.cover, Question.image — estoura com
# InvalidStorageError. Era um erro que so apareceria em producao, porque em
# desenvolvimento este arquivo nem e carregado.
STORAGES = {
    'default': {
        'BACKEND': 'django.core.files.storage.FileSystemStorage',
    },
    'staticfiles': {
        # Manifest: cada arquivo ganha um hash no nome, entao o navegador pode
        # guardar para sempre e ainda assim receber a versao nova quando muda.
        # Compressed: gera .gz/.br ao lado, e o whitenoise serve o menor.
        'BACKEND': 'whitenoise.storage.CompressedManifestStaticFilesStorage',
    },
}

# Esta linha vem ANTES do SECURE_SSL_REDIRECT porque sem ela o redirect vira um
# laco infinito, e o site nao abre.
# O Railway termina o HTTPS no proxy dele e repassa a requisicao para a
# aplicacao em HTTP puro, avisando o esquema original neste cabecalho. O
# SecurityMiddleware redireciona quando `request.is_secure()` e falso, e
# is_secure() so consulta o cabecalho se este ajuste existir. Sem ele: toda
# requisicao parece HTTP, o Django manda para HTTPS, o proxy devolve em HTTP, e
# assim para sempre.
# Confiar num cabecalho enviado pelo cliente so e seguro porque o proxy do
# Railway o REESCREVE em toda requisicao; num servidor exposto direto, sem proxy
# na frente, isto deixaria qualquer um se declarar seguro.
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')

SECURE_SSL_REDIRECT = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True

# HSTS: o navegador passa a recusar HTTP neste dominio sozinho, sem nem tentar
# a primeira requisicao insegura.
# Comeca em 1 hora de proposito, e nao no ano inteiro que se ve por ai: o prazo
# fica GRAVADO no navegador de quem visitou, e nao ha como voltar atras
# remotamente. Se algo estiver errado no certificado, um valor alto tranca os
# visitantes fora do site por um ano. Depois do deploy funcionando, sobe.
SECURE_HSTS_SECONDS = 3600
# includeSubDomains e preload ficam de fora ate existir dominio proprio: eles
# valeriam para subdominios que ainda nem foram criados.
SECURE_HSTS_INCLUDE_SUBDOMAINS = False
SECURE_HSTS_PRELOAD = False
