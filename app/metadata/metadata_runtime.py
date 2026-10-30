"""Read-only next execution projection for an administrator policy."""
import sqlalchemy as sa

import app.metadata.metadata_schedule as metadata_schedule
import app.metadata.metadata_settings as metadata_settings
from database.models import MetadataBackfill, MetadataJob, MetadataJobItem, MetadataProvider, now


def status(session, policy, active):
    schedule = active["schedule"] if active else policy.draft.get("schedule", metadata_schedule.default_schedule())
    moment = now()
    opened, next_window = metadata_schedule.window(schedule, moment)
    base = {"timezone": schedule["timezone"],
            "nextWindowAt": None if opened else next_window.isoformat(),
            "nextRunAt": None, "waitingReason": None}
    if not active or not policy.enabled:
        return base
    if policy.paused:
        base["waitingReason"] = "paused"
        return base
    rows = session.execute(sa.select(MetadataJobItem.provider,
        sa.func.min(MetadataJobItem.next_at),
        sa.func.bool_or(MetadataJobItem.next_at.is_(None)))
        .join(MetadataJob, MetadataJob.id == MetadataJobItem.job_id)
        .where(MetadataJob.policy_owner_id == policy.owner_id,
               MetadataJob.policy_version == policy.active_version,
               MetadataJobItem.status == "queued")
        .group_by(MetadataJobItem.provider)).all()
    choices = []
    blocked = False
    for provider, next_item, has_immediate in rows:
        earliest = moment if has_immediate or next_item is None else max(moment, next_item)
        reason = "ready_delay" if earliest > moment else None
        if provider != "filename":
            setting = session.get(MetadataProvider, provider)
            provider_time = metadata_settings.next_available(setting, moment)
            if provider_time is None:
                blocked = True
                continue
            if provider_time > earliest:
                earliest, reason = provider_time, "provider_cooldown"
        opened_at_candidate, window_time = metadata_schedule.window(schedule, earliest)
        if not opened_at_candidate:
            earliest, reason = window_time, "outside_window"
        choices.append((earliest, reason))
    if not choices:
        task = session.scalar(sa.select(MetadataBackfill).where(
            MetadataBackfill.owner_id == policy.owner_id,
            MetadataBackfill.policy_version == policy.active_version,
            MetadataBackfill.status == "running").order_by(MetadataBackfill.created_at).limit(1))
        if task:
            earliest = max(moment, task.next_at) if task.next_at else moment
            opened_at_candidate, window_time = metadata_schedule.window(schedule, earliest)
            base["nextRunAt"] = (earliest if opened_at_candidate else window_time).isoformat()
            base["waitingReason"] = None if opened_at_candidate and earliest <= moment else (
                "outside_window" if not opened_at_candidate else "ready_delay")
        elif blocked:
            base["waitingReason"] = "provider_paused"
        elif not opened:
            base["waitingReason"] = "outside_window"
        return base
    earliest, reason = min(choices, key=lambda value: value[0])
    base["nextRunAt"] = earliest.isoformat()
    base["waitingReason"] = "outside_window" if not opened else reason
    return base
