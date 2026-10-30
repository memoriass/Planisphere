"""Synthetic provider diagnostics with shared reservation and no user-media input."""
from hashlib import md5

from flask import abort

import app.metadata.metadata_providers as metadata_providers
import app.metadata.metadata_settings as metadata_settings
from database.models import MetadataProvider, now
from app.metadata.metadata_worker import synthetic_png


def synthetic_result(provider, setting, mode, secret):
    picture = synthetic_png()
    if provider == "danbooru":
        return metadata_providers.request(provider, setting, digest=md5(picture, usedforsecurity=False).hexdigest())
    return metadata_providers.request(provider, setting, key=secret, image=picture,
                                      test=provider == "vision" and mode == "connection")


def run(session, provider, data):
    if data not in ({"confirmTransmission": True, "mode": "connection"},
                    {"confirmTransmission": True, "mode": "candidate"}):
        abort(400, description="请确认合成测试的目标服务与模式。")
    mode = data["mode"]
    if provider == "filename":
        item = type("SyntheticMedia", (), {"filename": "1-2 - Test - Synthetic[pid=123].png"})()
        result = metadata_providers.filename(item)
        return {"provider": provider, "connection": "passed", "capability": "passed" if result else "no_match",
                "checkedAt": now().isoformat(), "detail": "本机解析合成文件名，不外发。",
                "candidateCount": len(result), "nextAllowedAt": None}
    if provider not in metadata_settings.PROVIDERS:
        abort(404, description="找不到元数据提供者。")
    setting = session.get(MetadataProvider, provider)
    configured = (provider != "vision" or setting.base_url and setting.model) and (
        provider != "saucenao" or setting.api_key_cipher)
    if not configured:
        return {"provider": provider, "connection": "not_configured", "capability": "not_configured",
                "checkedAt": None, "detail": "请先在系统设置配置接入地址、模型或密钥。",
                "candidateCount": 0, "nextAllowedAt": None}
    try:
        setting = metadata_settings.reserve(session, provider, allow_disabled=True)
        secret = metadata_settings.key_for(setting)
        session.commit()
    except metadata_settings.WaitUntil as wait:
        session.rollback()
        return {"provider": provider, "connection": setting.diagnostic_connection,
                "capability": setting.diagnostic_capability, "checkedAt": None,
                "detail": "共享调用间隔或额度尚未结束。", "candidateCount": 0,
                "nextAllowedAt": wait.when.isoformat()}
    try:
        results = synthetic_result(provider, setting, mode, secret)
        session.rollback()
        setting = session.get(MetadataProvider, provider, with_for_update=True)
        metadata_settings.finish(session, provider)
        setting.diagnostic_checked_at = now()
        setting.diagnostic_connection = "passed"
        setting.diagnostic_capability = ("passed" if any(
            candidate["values"].get("title") or candidate["values"].get("tags") or
            candidate["values"].get("sourceUrl") for candidate in results) else "no_match") if mode == "candidate" else "not_tested"
        setting.diagnostic_detail = ("合成请求已得到有效响应；未找到匹配候选。" if mode == "candidate" and
                                     setting.diagnostic_capability == "no_match" else "合成请求已得到有效响应。")
        session.flush()
        return {"provider": provider, "connection": setting.diagnostic_connection,
                "capability": setting.diagnostic_capability,
                "checkedAt": setting.diagnostic_checked_at.isoformat(),
                "detail": setting.diagnostic_detail, "candidateCount": len(results),
                "nextAllowedAt": setting.next_allowed_at.isoformat() if setting.next_allowed_at else None}
    except metadata_providers.ProviderError as error:
        session.rollback()
        setting = session.get(MetadataProvider, provider, with_for_update=True)
        if error.auth_failure:
            metadata_settings.pause_auth(session, provider)
        else:
            metadata_settings.finish(session, provider, retry_after=error.retry_after)
        setting.diagnostic_checked_at = now()
        setting.diagnostic_connection = "failed"
        setting.diagnostic_capability = "failed"
        setting.diagnostic_detail = str(error)[:300]
        session.flush()
        return {"provider": provider, "connection": "failed", "capability": "failed",
                "checkedAt": setting.diagnostic_checked_at.isoformat(), "detail": setting.diagnostic_detail,
                "candidateCount": 0,
                "nextAllowedAt": setting.next_allowed_at.isoformat() if setting.next_allowed_at else None}
    except Exception:
        session.rollback()
        metadata_settings.finish(session, provider)
        session.commit()
        raise
