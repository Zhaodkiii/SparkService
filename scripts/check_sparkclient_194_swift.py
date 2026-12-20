"""Decode offline Django responses with Swift declarations extracted from SparkClient 1.9.4."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from datetime import timedelta
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
CLIENT = ROOT.parent / 'LookHealthClient/SparkClient/SparkClient'
REV = 'c7b4b60f'


def original(relative):
    return subprocess.check_output(['git', '-C', CLIENT, 'show', f'{REV}:./Projects/{relative}'], text=True)


def declaration(text, start):
    first = text.index(start)
    depth = 0
    for i in range(text.index('{', first), len(text)):
        depth += int(text[i] == '{') - int(text[i] == '}')
        if not depth:
            return text[first:i+1]
    raise ValueError(start)


def offline(event, args):
    if event in {'socket.connect', 'socket.getaddrinfo', 'socket.sendto'}:
        raise OSError('Local serialization test only')


def run():
    os.chdir(ROOT)
    os.environ.pop('SPARK_TEST_MYSQL_SOCKET', None)
    os.environ['DJANGO_SETTINGS_MODULE'] = 'SparkService.test_settings'
    os.environ['LOG_API_IO_ENABLED'] = 'false'
    sys.path.insert(0, str(ROOT))
    sys.addaudithook(offline)
    import django
    django.setup()
    from django.test.runner import DiscoverRunner
    from django.test import override_settings
    from django.utils import timezone
    from rest_framework.test import APIClient
    from ai_config.models import TrialApplication

    DiscoverRunner(verbosity=0).setup_databases()
    core = 'Core/Networking/'
    common = original('Foundation/Extensions/Codable+Extensions.swift')
    swift = ['import Foundation', common[:common.index('// MARK:')],
             'extension JSONDecoder {' + declaration(common, 'nonisolated static var `default`: JSONDecoder') + '}',
             declaration(original(core+'SparkNetworkEngine.swift'), 'struct BackendWrappedResponse')]
    groups = {
        'Networking/API/Auth/AuthAPI': ['DeviceLoginResult', 'CurrentSessionResult'],
        'Networking/API/Device/DeviceAPI': ['DeviceRegisterResult'],
        'Networking/API/Account/AccountIdentityAPI': ['IdentityStatusDTO', 'IdentityListResult'],
        'Networking/API/Version/SparkVersionAPI': ['CheckResponse', 'ActionResponse'],
        'Networking/API/OCR/OCRAPI': ['OCRSTSCredentialsResponse'],
        'FileStorage/FileStorageModels': ['ManagedFileRecord'],
        'Subscriptions/Networking/SparkSubscriptionAPI': ['Source', 'Summary'],
    }
    for file, names in groups.items():
        text = original('Core/' + file + '.swift')
        swift.extend(declaration(text, 'struct ' + name + ':') for name in names)
    swift.append('var failed = false')
    client = APIClient()
    mobile = dict(device_id='swift-local-194', bundle_id='cn.Zhaodk.Health')
    with tempfile.TemporaryDirectory() as tmp:
        def capture(name, response):
            assert 200 <= response.status_code < 300, (name, response.status_code)
            Path(tmp, name).write_bytes(response.content)
            swift.append(f'''do {{
                let data = try Data(contentsOf: URL(fileURLWithPath:"{name}"))
                let value = try JSONDecoder.default.decode(BackendWrappedResponse<{name}>.self, from:data)
                precondition(value.code == 0)
                print("OK {name}")
            }} catch {{ print("Failed {name}", error); failed = true }}''')
            return response.json()['data']
        def post(route, data):
            return client.post('/api/v1/' + route + '/', data, format='json')

        args = dict(mobile, platform='iOS')
        version = capture('CheckResponse', client.get('/api/v1/version/check/', dict(args, version='1.9.4')))
        capture('ActionResponse', post('version/action', dict(args, check_log_id=version['checkLogId'], action='dismissed')))
        capture('DeviceRegisterResult', post('device/register', dict(args, bundle_identifier=mobile['bundle_id'],
                                                                    app_version='1.9.4')))
        login = capture('DeviceLoginResult', post('auth/device/login', dict(mobile, device_secret='synthetic-only-194-device')))
        client.credentials(HTTP_AUTHORIZATION='Bearer ' + login['access_token'])
        TrialApplication.objects.update_or_create(user_id=login['user_id'], defaults=dict(
            status='active', started_at=timezone.now(), expires_at=timezone.now()+timedelta(days=5)))
        capture('CurrentSessionResult', client.get('/api/v1/auth/session/'))
        capture('IdentityListResult', client.get('/api/v1/accounts/identities/', {'bundle_id': mobile['bundle_id']}))
        capture('Summary', client.get('/api/v1/subscriptions/me/'))
        with override_settings(ALLOWED_HOSTS=['api.dreamwhale.top'], SECRET_KEY='only-for-local-swift-test',
                               ALIYUN_ACCESS_KEY_ID='local', ALIYUN_ACCESS_KEY_SECRET='local'):
            client.force_authenticate(TrialApplication.objects.get(user_id=login['user_id']).user)
            client.defaults['HTTP_HOST'] = 'api.dreamwhale.top'
            capture('OCRSTSCredentialsResponse', client.get('/api/v1/oss/sts/credentials/'))
            uid = '57851BC0-F902-4312-B953-67F68867A87A'
            with patch('file_manager.legacy_upload.attachment_bucket') as bucket:
                meta = bucket.return_value.head_object.return_value
                meta.content_length, meta.etag = 1, '1' * 32
                capture('ManagedFileRecord', post('files/register', dict(
                    file_uuid=uid, file_size=1, file_md5=meta.etag, original_name='report.pdf',
                    mime_type='application/pdf', object_key=f'SparkClient/20261220/{uid}/report.pdf',
                    business_type='chat_attachment', business_id=uid)))
        swift.append('if failed { exit(1) }')
        Path(tmp, 'check.swift').write_text('\n'.join(swift))
        subprocess.run(['swift', 'check.swift'], cwd=tmp, check=True)


if __name__ == '__main__':
    run()
