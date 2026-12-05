"""Deleting what is no longer needed, once a day (D-030).

Without this every table that records something grows forever. What goes:

- run logs (the full text) after `keep_run_logs_days`; the run keeps its status
  and error, so history still shows what happened;
- runs and end-of-day checks after `keep_runs_days`;
- audit events after `keep_audit_days`;
- web sessions once they have expired;
- API tokens 30 days after they were revoked or expired (the tokens page shows
  them as revoked or expired until then);
- device grants a day after they expired (also done by checkin.device).

Run dates are the person's local dates; a day of slack either way doesn't matter
at these lengths, so the cut-off uses the UTC date.
"""
import datetime
import logging

from sqlalchemy import and_, delete, or_, select

from checkin.db.models import ApiToken, AuditEvent, DayCheck, DeviceGrant, PlannedRun, RunLog, WebSession

log = logging.getLogger("checkin.retention")
DEAD_TOKEN_DAYS = 30


def prune(db, settings, now):
    """Delete old rows; returns {table: rows deleted}. `now` is naive UTC."""
    today = now.date()
    days = datetime.timedelta
    old_logs = select(PlannedRun.id).where(PlannedRun.date < today - days(settings.keep_run_logs_days))
    old_runs = PlannedRun.date < today - days(settings.keep_runs_days)
    dead_token = now - days(DEAD_TOKEN_DAYS)
    deleted = {
        "run_logs": db.execute(delete(RunLog).where(RunLog.run_id.in_(old_logs))).rowcount,
        "planned_runs": db.execute(delete(PlannedRun).where(old_runs)).rowcount,
        "day_checks": db.execute(delete(DayCheck).where(DayCheck.date < today - days(settings.keep_runs_days)))
        .rowcount,
        "audit_events": db.execute(delete(AuditEvent).where(AuditEvent.at < now - days(settings.keep_audit_days)))
        .rowcount,
        "web_sessions": db.execute(delete(WebSession).where(WebSession.expires_at <= now)).rowcount,
        "device_grants": db.execute(delete(DeviceGrant).where(DeviceGrant.expires_at < now - days(1))).rowcount,
        "api_tokens": db.execute(delete(ApiToken).where(or_(
            ApiToken.revoked_at < dead_token,
            and_(ApiToken.expires_at.is_not(None), ApiToken.expires_at < dead_token)))).rowcount,
    }
    deleted = {k: v for k, v in deleted.items() if v}
    if deleted:
        log.info("retention: deleted %s", ", ".join(f"{v} {k}" for k, v in sorted(deleted.items())))
    return deleted
