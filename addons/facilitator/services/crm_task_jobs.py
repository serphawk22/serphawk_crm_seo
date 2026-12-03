"""
Background job handler for retrying CRM task creation outbox events.
Registered on 'crm.task_create'.
"""
import logging
from sqlmodel import select

from .. import audit
from ..db import session_scope, utcnow
from ..jobs import PermanentJobError, register
from ..models import FacActionItem

log = logging.getLogger("facilitator.crm_tasks")

JOB_CRM_TASK_CREATE = "crm.task_create"


def handle_crm_task_create(payload: dict, job) -> None:
    tenant_id = payload.get("tenant_id")
    action_item_id = payload.get("action_item_id")
    meeting_id = payload.get("meeting_id")
    crm_payload = payload.get("crm_payload")
    actor_user_id = payload.get("actor_user_id")

    if not action_item_id or not tenant_id or not crm_payload:
        raise PermanentJobError("Invalid CRM task creation payload")

    with session_scope() as session:
        item = session.exec(
            select(FacActionItem).where(
                FacActionItem.tenant_id == tenant_id,
                FacActionItem.id == action_item_id,
            )
        ).first()

        if item is None:
            raise PermanentJobError(f"Action item {action_item_id} not found")

        # If already synced, mark status and return
        if item.crm_task_id:
            item.crm_sync_status = "SYNCED"
            item.crm_sync_error = None
            item.crm_synced_at = utcnow()
            session.add(item)
            return

        from modules.crm_tasks import create_crm_task
        try:
            res = create_crm_task(
                crm_payload,
                tenant_id=tenant_id,
                actor_user_id=actor_user_id,
            )
            crm_task = res["task"]
            item.crm_task_id = crm_task["id"]
            item.crm_sync_status = "SYNCED"
            item.crm_sync_error = None
            item.crm_synced_at = utcnow()
            session.add(item)
            audit.record(
                session,
                entity_type="Meeting",
                entity_id=meeting_id,
                action="meeting.action_item_synced_to_crm_task",
                actor=None,
                metadata={"actionItemId": action_item_id, "crmTaskId": crm_task["id"]},
            )
        except Exception as exc:
            item.crm_sync_status = "FAILED" if getattr(job, "attempts", 0) + 1 >= getattr(job, "max_attempts", 5) else "PENDING"
            item.crm_sync_error = str(exc)
            session.add(item)
            raise


register(JOB_CRM_TASK_CREATE, handle_crm_task_create, max_attempts=5, backoff_base=15)
