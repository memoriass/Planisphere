"""Bounded per-candidate decisions with independent savepoints."""
import logging

from flask import abort
from werkzeug.exceptions import HTTPException

import app.metadata.metadata_apply as metadata_apply
import app.metadata.metadata_automation as metadata_automation
import app.metadata.metadata_jobs as metadata_jobs
from database.models import MetadataAutomationPolicy

log = logging.getLogger(__name__)


def decide_one(session, admin_id, action):
    media = metadata_jobs.allowed_media(session, action["mediaId"], admin_id)
    policy = session.get(MetadataAutomationPolicy, admin_id)
    if (not policy or not policy.active or policy.active_version != policy.version or
            not metadata_automation.in_scope(session, media, policy)):
        abort(409, description="图片已不在当前自动策略范围。")
    if action["decision"] == "reject":
        return metadata_apply.reject(session, admin_id, action["mediaId"],
                                     action["candidateId"], action["version"])
    result = metadata_apply.apply(session, admin_id, action["mediaId"], action["candidateId"],
        {"version": action["version"], "fields": action["fields"], "confirm": True})
    return {"candidateId": action["candidateId"], **result}


def batch(session, admin_id, data):
    if set(data) != {"confirm", "actions"} or data["confirm"] is not True or not isinstance(data["actions"], list) or not 1 <= len(data["actions"]) <= 20:
        abort(400, description="请选择 1–20 个候选并确认审批。")
    seen = set()
    for action in data["actions"]:
        if (not isinstance(action, dict) or
                set(action) != ({"mediaId", "candidateId", "decision", "version", "fields"}
                                if action.get("decision") == "accept" else
                                {"mediaId", "candidateId", "decision", "version"}) or
                type(action["mediaId"]) is not int or action["mediaId"] <= 0 or
                not isinstance(action["candidateId"], str) or len(action["candidateId"]) != 32 or
                action["candidateId"] in seen or type(action["version"]) is not int or
                action["decision"] not in ("accept", "reject") or
                action["decision"] == "accept" and (not isinstance(action["fields"], list) or
                    not action["fields"])):
            abort(400, description="审批项目格式或候选重复。")
        seen.add(action["candidateId"])
    outcomes = []
    for action in data["actions"]:
        try:
            with session.begin_nested():
                result = decide_one(session, admin_id, action)
            outcomes.append(result)
        except HTTPException as error:
            outcomes.append({"candidateId": action["candidateId"], "status": "failed",
                             "error": error.description})
        except Exception:
            log.exception("Metadata review item failed")
            outcomes.append({"candidateId": action["candidateId"], "status": "failed",
                             "error": "此候选未处理，请稍后重试。"})
    return {"items": outcomes}
