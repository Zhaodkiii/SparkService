"""Self-contained local regression suite. Never load a developer's .env."""
from .settings import *  # noqa: F403

DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}}
LOGGING_CONFIG = None
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
CELERY_BROKER_URL = "memory://"
CELERY_RESULT_BACKEND = "cache+memory://"
CHANNEL_LAYERS = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}
CACHES = {name: {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": name}
          for name in ("default", "material_pagination", "billing")}
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "testserver"]
# Historical synthetic client names in the pre-merge regression fixtures.
ADDITIONAL_CLIENT_BUNDLES = ('cn.zdk.SupportClient','com.spark','com.spark.test','com.sparkclient.ios')

# Older health migrations contain MySQL-only ALTER TABLE statements.
# Opt into full migration rehearsals only on a dedicated local Unix socket.
import os
_socket = os.environ.get('SPARK_TEST_MYSQL_SOCKET')
if _socket:
    if not _socket.startswith('/tmp/tdmysql.') or not _socket.endswith('/db.sock') or '..' in _socket:
        raise ValueError("Expected a dedicated disposable MySQL socket")
    DATABASES['default'] = {
        'ENGINE':'django.db.backends.mysql','USER':'root','HOST':_socket,
        'NAME':'merge_rehearsal', 'OPTIONS': {'charset': 'utf8mb4'},
    }
else:
    DATABASES['default']['TEST'] = {'MIGRATE': False}
SECURE_SSL_REDIRECT = False

ALIYUN_OSS_BUCKET = "test-bucket"
ALIYUN_OSS_ENDPOINT = "https://oss.example.invalid"
