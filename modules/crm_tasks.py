"""
Core CRM Task creation and lifecycle helper.
Used by both the CRM /tasks endpoint and integration add-ons (such as Facilitator).
"""
from datetime import datetime, timezone
from typing import Any, Dict, Optional
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

import database
from database import Notification, Task
from modules.tenant_scope import current_tenant_id

# Status normalizer (same vocabulary as main.py)
_TASK_STATUS_MAP: Dict[str, str] = {
    "todo": "Todo",
    "Todo": "Todo",
    "TODO": "Todo",
    "pending": "Todo",
    "inprogress": "In Progress",
    "InProgress": "In Progress",
    "INPROGRESS": "In Progress",
    "in_progress": "In Progress",
    "In Progress": "In Progress",
    "inqa": "In QA",
    "InQA": "In QA",
    "in_qa": "In QA",
    "In QA": "In QA",
    "qa": "In QA",
    "QA": "In QA",
    "done": "Done",
    "Done": "Done",
    "DONE": "Done",
    "completed": "Done",
}


def normalize_task_status(s: Optional[str]) -> str:
    if not s:
        return "Todo"
    return _TASK_STATUS_MAP.get(s, _TASK_STATUS_MAP.get(s.lower(), s))


def create_crm_task(
    data: Dict[str, Any],
    session: Optional[Session] = None,
    tenant_id: Optional[int] = None,
    actor_user_id: Optional[int] = None,
    send_notifications: bool = True,
) -> Dict[str, Any]:
    """
    Safely and idempotently create a CRM task.

    Guarantees:
      - Database-level uniqueness on (tenant_id, action_item_id) when action_item_id is set.
      - If action_item_id is already present for this tenant, returns the existing task
        with already_existed=True and skips duplicate notifications.
      - Handles concurrent insertion races via savepoint rollback and re-query.
      - Stamping of tenant_id and created_by.
      - Dispatches in-app and WhatsApp notifications only for newly created tasks.
    """
    owns_session = session is None
    if session is None:
        session = Session(database.engine)

    try:
        tid = tenant_id if tenant_id is not None else current_tenant_id.get()
        task_data = dict(data)
        if tid is not None and "tenant_id" not in task_data:
            task_data["tenant_id"] = tid
        if actor_user_id is not None and not task_data.get("created_by"):
            task_data["created_by"] = actor_user_id

        task_data["status"] = normalize_task_status(task_data.get("status"))

        action_item_id = task_data.get("action_item_id")
        fac_task_id = task_data.get("fac_task_id")
        effective_tid = task_data.get("tenant_id")

        # 1. Idempotency pre-check
        if action_item_id and effective_tid:
            existing = session.exec(
                select(Task).where(
                    Task.tenant_id == effective_tid,
                    Task.action_item_id == str(action_item_id),
                )
            ).first()
            if existing:
                return {"task": _task_to_dict(existing, session), "already_existed": True}
        if fac_task_id and effective_tid:
            existing = session.exec(
                select(Task).where(
                    Task.tenant_id == effective_tid,
                    Task.fac_task_id == str(fac_task_id),
                )
            ).first()
            if existing:
                return {"task": _task_to_dict(existing, session), "already_existed": True}

        # 2. Insertion with concurrency collision protection
        t = Task(**task_data)
        try:
            with session.begin_nested():
                session.add(t)
                session.flush()
        except IntegrityError:
            # Race condition: another concurrent call inserted the task with (tenant_id, action_item_id)
            if action_item_id and effective_tid:
                existing = session.exec(
                    select(Task).where(
                        Task.tenant_id == effective_tid,
                        Task.action_item_id == str(action_item_id),
                    )
                ).first()
                if existing:
                    return {"task": _task_to_dict(existing, session), "already_existed": True}
            raise

        session.commit()
        session.refresh(t)

        # Mirror into TaskSheetEntry so it also immediately shows on Sales & Staff Task Sheet (/task-sheet)
        try:
            from database import TaskSheetEntry, User
            work_d = datetime.now(timezone.utc).strftime("%Y-%m-%d")
            target_uid = t.assigned_to or t.created_by
            if not target_uid and t.tenant_id:
                tenant_admin = session.exec(
                    select(User).where(User.tenant_id == t.tenant_id, User.role == "Admin")
                ).first()
                tenant_any = tenant_admin or session.exec(
                    select(User).where(User.tenant_id == t.tenant_id)
                ).first()
                target_uid = tenant_any.id if tenant_any else None
            if target_uid:
                marker = f"crm_task_id:{t.id}"
                existing_ts = session.exec(select(TaskSheetEntry).where(
                    TaskSheetEntry.tenant_id == t.tenant_id,
                    TaskSheetEntry.proof_of_work == marker,
                )).first()
                if not existing_ts:
                    ts_entry = TaskSheetEntry(
                        tenant_id=t.tenant_id,
                        user_id=target_uid,
                        work_date=work_d,
                        area="Operations",
                        summary=t.title,
                        status=t.status if t.status in ("Done", "In Progress", "Todo") else "Todo",
                        expected_date=t.due_date,
                        proof_of_work=marker,
                    )
                    session.add(ts_entry)
                    session.commit()
        except Exception as ts_err:
            print(f"[crm_tasks] Warning: Could not mirror to TaskSheetEntry: {ts_err}")

        # 3. Notifications only for newly created tasks
        if send_notifications and t.assigned_to:
            try:
                notif = Notification(
                    tenant_id=t.tenant_id,
                    user_id=t.assigned_to,
                    title="New Task Assigned",
                    message=f"You have been assigned: {t.title}",
                    type="info",
                    link="/tasks",
                )
                session.add(notif)
                session.commit()
            except Exception as notif_err:
                print(f"[crm_tasks] Warning: Could not create in-app notification: {notif_err}")

        if send_notifications:
            try:
                from modules.whatsapp import send_ai_polished_whatsapp_message
                base_url = "https://crm-seo.allytechcourses.com"
                send_ai_polished_whatsapp_message(
                    "New Task Created", _task_to_dict(t, session), f"{base_url}/tasks"
                )
            except Exception:
                # WhatsApp is best-effort and non-blocking
                pass

        return {"task": _task_to_dict(t, session), "already_existed": False}
    finally:
        if owns_session:
            session.close()


def _task_to_dict(t: Task, session: Session) -> dict:
    from database import User, ClientProfile
    assignee = session.get(User, t.assigned_to) if t.assigned_to else None
    creator = session.get(User, t.created_by) if t.created_by else None
    client = session.get(ClientProfile, t.client_id) if t.client_id else None
    client_user = session.get(User, client.userId) if client and client.userId else None

    student = batch = None
    if getattr(t, "student_id", None) or getattr(t, "batch_id", None):
        try:
            from addons.institute.models import Batch, Student
            student = session.get(Student, t.student_id) if t.student_id else None
            batch = session.get(Batch, t.batch_id) if t.batch_id else None
        except Exception:
            pass

    return {
        "id": t.id,
        "title": t.title,
        "description": t.description,
        "status": t.status,
        "priority": t.priority,
        "due_date": t.due_date,
        "client_id": t.client_id,
        "lead_id": t.lead_id,
        "client_name": client_user.name if client_user else (client.companyName if client else None),
        "project_id": t.project_id,
        "assigned_to": t.assigned_to,
        "assignee_name": assignee.name if assignee else None,
        "created_by": t.created_by,
        "creator_name": creator.name if creator else None,
        "meeting_id": getattr(t, "meeting_id", None),
        "action_item_id": getattr(t, "action_item_id", None),
        "created_at": t.created_at.isoformat() if hasattr(t.created_at, "isoformat") else str(t.created_at),
        "updated_at": t.updated_at.isoformat() if hasattr(t.updated_at, "isoformat") else str(t.updated_at),
        "student_id": getattr(t, "student_id", None),
        "student_name": student.name if student else None,
        "batch_id": getattr(t, "batch_id", None),
        "batch_name": batch.batch_name if batch else None,
        "submission_url": getattr(t, "submission_url", None),
        "submission_file": getattr(t, "submission_file", None),
        "submission_notes": getattr(t, "submission_notes", None),
        "submitted_at": t.submitted_at.isoformat() if getattr(t, "submitted_at", None) else None,
        "is_submitted": bool(getattr(t, "submission_url", None) or getattr(t, "submission_file", None) or t.status == "Done"),
    }
