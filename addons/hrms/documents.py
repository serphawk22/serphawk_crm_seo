"""Employee document uploads and verification using private object storage."""
from datetime import date
from urllib.parse import quote
from uuid import uuid4

from fastapi import File, Form, HTTPException, Response, UploadFile

from addons.recruitment.files import document_input, storage_failure
from addons.recruitment.models import utcnow
from addons.recruitment.schemas import NoteInput
from addons.recruitment.storage import PrivateFiles

from .access import Actor, DB, audit, employee_visible, get_record, lock_company, require, scoped
from .models import Employee, EmployeeDocument
from .routes import router

CATEGORIES = {"Identity", "Address", "Education", "Experience", "Bank details", "Signed policy", "Supporting"}


def can_access(v, document):
    return v.role == "Admin" or (document.category == "Bank details" and (v.payroll or v.employee_id == document.employee_id)) or (
        document.category != "Bank details" and (v.hr or v.employee_id == document.employee_id)
    )


def data(row):
    return row.model_dump(exclude={"tenant_id", "object_key"})


@router.get("/employees/{employee_id}/documents")
def list_documents(employee_id: int, session: DB, v: Actor):
    if not v.payroll:
        employee_visible(session, v, employee_id)
    return [data(row) for row in session.exec(scoped(EmployeeDocument, v).where(EmployeeDocument.employee_id == employee_id))
            if can_access(v, row)]


@router.post("/employees/{employee_id}/documents", status_code=201)
def upload(employee_id: int, session: DB, v: Actor, file: UploadFile = File(...), category: str = Form(...),
           expires_on: date | None = Form(None)):
    require(v.hr or v.employee_id == employee_id)
    if category not in CATEGORIES:
        raise HTTPException(422, "Select an employee document category")
    filename, suffix, mime, content = document_input(file, False)
    lock_company(session, v)
    get_record(session, v, Employee, employee_id, lock=True)
    row = EmployeeDocument(tenant_id=v.tenant_id, employee_id=employee_id, category=category, filename=filename,
                           expires_on=expires_on, object_key=f"hrms/{v.tenant_id}/{employee_id}/{uuid4().hex}{suffix}")
    require(can_access(v, row))
    try:
        PrivateFiles().put(row.object_key, content, mime)
    except HTTPException:
        raise
    except Exception:
        raise storage_failure() from None
    session.add(row)
    session.flush()
    audit(session, v, "document_uploaded", row.id, employee_id, category=category)
    result = data(row)
    session.commit()
    return result


@router.get("/documents/{document_id}/download")
def download(document_id: int, session: DB, v: Actor):
    row = get_record(session, v, EmployeeDocument, document_id)
    require(can_access(v, row))
    try:
        content = PrivateFiles().get(row.object_key)
    except HTTPException:
        raise
    except Exception:
        raise storage_failure() from None
    filename = quote(row.filename, safe="")
    audit(session, v, "document_downloaded", row.id, row.employee_id)
    session.commit()
    return Response(content, media_type="application/octet-stream",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{filename}", "Cache-Control": "no-store"})


@router.post("/documents/{document_id}/delete")
def delete_document(document_id: int, body: NoteInput, session: DB, v: Actor):
    require(v.role == "Admin")
    lock_company(session, v)
    row = get_record(session, v, EmployeeDocument, document_id, lock=True)
    from .timeoff import LeaveRequest
    for request in session.exec(scoped(LeaveRequest, v).where(LeaveRequest.document_id == row.id)):
        request.document_id = None
    try:
        PrivateFiles().delete(row.object_key)
    except HTTPException:
        raise
    except Exception:
        raise storage_failure() from None
    audit(session, v, "document_deleted", row.id, row.employee_id, deletion_authorized=bool(body.text))
    session.delete(row)
    session.commit()
    return {"deleted": True}


@router.post("/documents/{document_id}/verify")
def verify(document_id: int, session: DB, v: Actor):
    row = get_record(session, v, EmployeeDocument, document_id, lock=True)
    require((v.hr or v.payroll) and can_access(v, row))
    row.verification = "Verified"
    row.verified_by = v.user_id
    row.verified_at = utcnow()
    audit(session, v, "document_verified", row.id, row.employee_id)
    result = data(row)
    session.commit()
    return result
