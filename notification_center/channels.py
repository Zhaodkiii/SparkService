"""Resolve explicit application bindings without modifying process-wide settings."""
import os
import re

from django.conf import settings

from accounts.services.identity_scope_service import IdentityScopeService as Identity


def profile(bundle, channel):
    bindings = settings.APP_CHANNEL_BINDINGS.get(bundle, {})
    if not isinstance(bindings, dict):
        return {}
    alias = bindings.get(channel)
    if alias is None:
        # Existing Health installations retain their original channel credentials.
        if Identity.is_travel(bundle):
            return {}
        return {'legacy': True}
    if not isinstance(alias, str) or not alias:
        return {}
    config = settings.CHANNEL_PROFILES.get(alias, {})
    if not isinstance(config, dict) or config.get('channel') != channel:
        return {}
    return {k: v for k, v in config.items() if k != 'legacy'}


def sms_settings(bundle):
    cfg = profile(bundle, 'sms')
    if cfg.get('legacy'):
        return dict(sign=settings.ALIYUN_SMS_SIGN_NAME, otp=settings.ALIYUN_SMS_OTP_TEMPLATE_CODE,
                    notification=settings.ALIYUN_SMS_NOTIFICATION_TEMPLATE_CODE,
                    banned=settings.ALIYUN_SMS_ACCOUNT_BANNED_TEMPLATE_CODE)
    return cfg


def mail_settings(bundle):
    cfg = profile(bundle, 'email')
    if cfg.get('legacy'):
        return dict(brand='DreamWhale', sender=settings.DEFAULT_FROM_EMAIL, support_url='https://dreamwhale.top')
    return cfg


def apns_settings(bundle, environment=''):
    cfg = profile(bundle, 'apns')
    if cfg.get('legacy'):
        cfg = {'environments': ['sandbox' if settings.APNS_USE_SANDBOX else 'production'],
               'key_id': settings.APNS_KEY_ID, 'team_id': settings.APNS_TEAM_ID,
               'key_path': settings.APNS_AUTH_KEY_PATH}
    else:
        prefix = cfg.get('credential_prefix', 'APNS')
        if not isinstance(prefix, str) or not re.fullmatch('[A-Z][A-Z0-9_]*', prefix):
            return {}
        cfg = {**cfg, 'key_path': os.getenv(prefix+'_AUTH_KEY_PATH',''),
               'team_id': os.getenv(prefix+'_TEAM_ID',''), 'key_id': os.getenv(prefix+'_KEY_ID','')}
    environments = cfg.get('environments', [])
    if not isinstance(environments, (list, tuple)):
        return {}
    env = environment or cfg.get('default_environment') or (environments[0] if len(environments)==1 else '')
    # SparkClient 1.9.4 did not send push_environment. Preserve the old
    # server selection only within the environments allowed by its binding.
    if not env and Identity.resolve(bundle) == Identity.HEALTH:
        env = 'sandbox' if settings.APNS_USE_SANDBOX else 'production'
    if env not in ('sandbox','production') or env not in environments:
        return {}
    return {**cfg, 'environment': env}


def device_topic(device):
    if not device:
        return ''
    bundle = device.bundle_id
    identifier = device.bundle_identifier
    if not bundle and Identity.resolve(identifier) == Identity.HEALTH:
        # Historical Health registrations sometimes only stored the real package name.
        return identifier
    return bundle if not identifier or identifier == bundle else ''


def permitted_device(device, expected_bundle):
    return bool(expected_bundle and device_topic(device) == expected_bundle)


def _binding_status(bundle, channel, alias, cfg):
    # Never return arbitrary configuration fields, exception text, or provider responses.
    if not cfg:
        if alias is None:
            return [], ['未绑定']
        if not isinstance(alias, str) or alias not in settings.CHANNEL_PROFILES:
            return [], ['未找到凭证引用']
        return [], ['凭证用途不匹配']
    if channel == 'apns':
        candidates = {env: apns_settings(bundle, env) for env in ('sandbox', 'production')}
        environments = [env for env, values in candidates.items() if values]
        if not environments:
            return [], ['推送环境或凭证前缀无效']
        fields = candidates[environments[0]]
        missing = [label for key, label in (
            ('key_id', 'Key ID'), ('team_id', 'Team ID'), ('key_path', '密钥路径')
        ) if not fields.get(key)]
        return environments, missing
    if channel == 'sms':
        fields = sms_settings(bundle)
        missing = [label for key, label in (('otp', '验证码模板'), ('sign', '短信签名'))
                   if not fields.get(key)]
        if not (settings.ALIYUN_SMS_ACCESS_KEY_ID and settings.ALIYUN_SMS_ACCESS_KEY_SECRET):
            missing.append('短信访问凭证')
        return [], missing
    fields = mail_settings(bundle)
    return [], [label for key, label in (
        ('sender', '发件人'), ('brand', '品牌'), ('support_url', '支持链接')
    ) if not fields.get(key)]


def binding_overview(bundles=None):
    """Safe for the administration UI. Report configuration, not verification."""
    rows = []
    for bundle in sorted(settings.ACCOUNT_IDENTITY_SCOPE_ALIASES):
        if bundles is not None and bundle not in bundles:
            continue
        binding = settings.APP_CHANNEL_BINDINGS.get(bundle, {})
        for channel in ('apns', 'sms', 'email'):
            cfg = profile(bundle, channel)
            alias = binding.get(channel) if isinstance(binding, dict) else None
            environments, missing = _binding_status(bundle, channel, alias, cfg)
            legacy = bool(cfg.get('legacy'))
            display_alias = 'legacy' if legacy else ''
            if alias is not None:
                valid_alias = (isinstance(alias, str) and alias in settings.CHANNEL_PROFILES
                               and re.fullmatch(r'[a-zA-Z0-9_.-]{1,64}', alias))
                display_alias = alias if valid_alias else '******'
            rows.append({'bundle_id': bundle, 'channel': channel, 'alias': display_alias,
                         'source': 'legacy' if legacy else 'explicit' if alias is not None else 'none',
                         'configured': not missing, 'missing': missing, 'environments': environments})
    return rows
