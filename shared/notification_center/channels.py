"""Resolve explicit application bindings without modifying process-wide settings."""
import re

from django.conf import settings

from accounts.services.identity_scope_service import IdentityScopeService as Identity


from infrastructure.providers.bindings import (
    profile as profile, sms_settings as sms_settings, mail_settings as mail_settings, apns_settings as apns_settings,
)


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
