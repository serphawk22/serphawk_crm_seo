"""Private candidate uploads, preview and policy-driven erasure."""
import json
import os
import subprocess
import sys
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote
from uuid import uuid4

from fastapi import File, Form, HTTPException, Response, UploadFile
from sqlalchemy import delete

from .access import application_scope, candidate_scope, event, lock_tenant, one, require, scope
from .models import Activity, Application, Candidate, CandidateDocument, Feedback, Interview, InterviewPanel, JoiningHandoff, Offer, utcnow
from .routes import Actor, DB, RECRUITERS, router
from .schemas import NoteInput
from .storage import PrivateFiles

FILE_LIMIT = 4 * 1024 * 1024
FORMATS = {
    ".pdf": ("application/pdf", b"%PDF-"),
    ".doc": ("application/msword", bytes.fromhex("d0cf11e0a1b11ae1")),
    ".docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", b"PK\x03\x04"),
    ".jpg": ("image/jpeg", b"\xff\xd8\xff"),
    ".jpeg": ("image/jpeg", b"\xff\xd8\xff"),
    ".png": ("image/png", b"\x89PNG\r\n\x1a\n"),
}
RESUME_TYPES = {".pdf", ".doc", ".docx"}


def document_input(file, resume):
    filename = Path((file.filename or "").replace("\\", "/")).name[:220]
    suffix = Path(filename).suffix.lower()
    formats = RESUME_TYPES if resume else FORMATS.keys()
    if suffix not in formats:
        raise HTTPException(415, "Choose a supported PDF, DOC, DOCX or image attachment")
    contents = file.file.read(FILE_LIMIT + 1)
    if len(contents) > FILE_LIMIT:
        raise HTTPException(413, "Choose a file no larger than 4 MB")
    media_type, signature = FORMATS[suffix]
    if not contents.startswith(signature):
        raise HTTPException(415, "The file contents do not match its extension")
    if suffix == ".docx":
        from zipfile import BadZipFile, ZipFile
        from io import BytesIO
        try:
            with ZipFile(BytesIO(contents)) as archive:
                if "word/document.xml" not in archive.namelist():
                    raise ValueError("Missing Word document")
        except (BadZipFile, ValueError):
            raise HTTPException(415, "Choose a valid DOCX document") from None
    return filename, suffix, media_type, contents


def parse_resume(contents, suffix):
    parser = Path(__file__).with_name("resume.py").resolve()
    with TemporaryDirectory(prefix="recruitment-parse-") as folder:
        source = Path(folder) / ("resume" + suffix)
        source.write_bytes(contents)
        try:
            env = {key: os.environ[key] for key in ("PATH", "SystemRoot", "WINDIR", "RECRUITMENT_OCR_LANG", "TESSDATA_PREFIX") if key in os.environ}
            env.update(TMP=folder, TEMP=folder, TMPDIR=folder, PYTHONDONTWRITEBYTECODE="1", PYTHON_DOTENV_DISABLED="1", BACKGROUND_JOBS="0", PYTHONIOENCODING="utf-8")
            result = subprocess.run([sys.executable, str(parser), str(source)], cwd=folder, env=env, capture_output=True,
                                    encoding="utf-8", timeout=45, check=True)
            return json.loads(result.stdout)
        except (OSError, ValueError, subprocess.SubprocessError):
            return {"text": "", "suggestions": {}, "warning": "Extraction could not finish. Review and enter the details manually."}


def document_data(document):
    return document.model_dump(exclude={"tenant_id", "object_key", "resume_text"})


def storage_failure():
    return HTTPException(503, "Private recruitment storage is unavailable. Try again or ask your administrator.")


@router.post("/resumes/preview")
def resume_preview(session: DB, v: Actor, file: UploadFile = File(...)):
    require(v.role in RECRUITERS and v.can("documents"))
    _, suffix, _, contents = document_input(file, True)
    result = parse_resume(contents, suffix)
    # No candidate profile is changed by extraction.
    return {"suggestions": result["suggestions"], "warning": result["warning"] or
            ("" if result["text"] else "No text could be extracted. Enter the information manually.")}


@router.post("/candidates/{candidate_id}/documents", status_code=201)
def upload_document(candidate_id: int, session: DB, v: Actor, file: UploadFile = File(...),
                    kind: str = Form("Resume"), application_id: int | None = Form(None)):
    require(v.role in RECRUITERS and v.can("documents"))
    candidate = one(session, candidate_scope(v), Candidate, candidate_id)
    require(v.leads_recruitment or v.user_id == candidate.recruiter_id)
    if kind not in {"Resume", "Supporting", "Pre-joining"} or (kind == "Pre-joining" and not application_id):
        raise HTTPException(422, "Select a document type and the application for pre-joining files")
    filename, suffix, media_type, contents = document_input(file, kind == "Resume")
    result = parse_resume(contents, suffix) if kind == "Resume" else None
    lock_tenant(session, v)
    candidate = one(session, candidate_scope(v), Candidate, candidate_id, lock=True)
    session.refresh(candidate)
    require(v.leads_recruitment or v.user_id == candidate.recruiter_id)
    if candidate.purge_pending:
        raise HTTPException(409, "Candidate deletion is in progress")
    if application_id:
        one(session, application_scope(v).where(Application.candidate_id == candidate_id), Application, application_id)
    key = f"recruitment/{v.tenant_id}/{candidate_id}/{uuid4().hex}{suffix}"
    try:
        store = PrivateFiles()
        store.put(key, contents, media_type)
    except HTTPException:
        raise
    except Exception:
        raise storage_failure() from None
    status = "Not requested"
    if result is not None:
        status = "Needs review" if result["text"] else "Extraction failed"
    row = CandidateDocument(tenant_id=v.tenant_id, candidate_id=candidate_id, application_id=application_id,
                            kind=kind, filename=filename, media_type=media_type, object_key=key, size=len(contents),
                            parse_status=status, resume_text=result["text"] if result else "",
                            suggestions={"fields": result["suggestions"], "warning": result["warning"]} if result else {})
    try:
        session.add(row)
        session.flush()
        event(session, v, "document", row.id, "document_uploaded", candidate_id=candidate_id, application_id=application_id)
    except Exception:
        session.rollback()
        try:
            store.delete(key)
        except Exception:
            # A bucket operation can fail independently. Infrastructure reconciles unreferenced objects.
            pass
        raise
    # Preserve the object if the commit outcome is unknown. Reconcile unreferenced objects from bucket inventory.
    session.commit()
    session.refresh(row)
    return document_data(row)


def available_documents(session, v, candidate):
    if not v.can("documents") or candidate.purge_pending:
        return []
    application_ids = application_scope(v).with_only_columns(Application.id)
    query = scope(CandidateDocument, v).where(
        CandidateDocument.candidate_id == candidate.id,
        (CandidateDocument.application_id == None) | CandidateDocument.application_id.in_(application_ids),  # noqa: E711
    )
    return [document_data(row) for row in session.exec(query.order_by(CandidateDocument.id.desc()))]


@router.get("/candidates/{candidate_id}/documents/{document_id}/download")
def download_document(candidate_id: int, document_id: int, session: DB, v: Actor):
    require(v.can("documents"))
    candidate = one(session, candidate_scope(v), Candidate, candidate_id, lock=True)
    if candidate.purge_pending:
        raise HTTPException(404, "Document not found")
    row = one(session, scope(CandidateDocument, v).where(CandidateDocument.candidate_id == candidate_id),
              CandidateDocument, document_id)
    if row.application_id:
        one(session, application_scope(v), Application, row.application_id)
    try:
        contents = PrivateFiles().get(row.object_key)
    except HTTPException:
        raise
    except Exception:
        raise storage_failure() from None
    filename = quote(row.filename, safe="")
    event(session, v, "document", row.id, "document_downloaded", candidate_id=candidate_id, application_id=row.application_id)
    session.commit()
    return Response(contents, media_type="application/octet-stream",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{filename}",
                             "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


@router.post("/candidates/{candidate_id}/documents/{document_id}/review")
def review_document(candidate_id: int, document_id: int, session: DB, v: Actor):
    require(v.role in RECRUITERS and v.can("documents"))
    candidate = one(session, candidate_scope(v), Candidate, candidate_id, lock=True)
    require(v.leads_recruitment or v.user_id == candidate.recruiter_id)
    if candidate.purge_pending:
        raise HTTPException(409, "Candidate deletion is in progress")
    row = one(session, scope(CandidateDocument, v).where(CandidateDocument.candidate_id == candidate_id),
              CandidateDocument, document_id)
    if row.application_id:
        one(session, application_scope(v), Application, row.application_id)
    if row.kind != "Resume":
        raise HTTPException(422, "Only resumes require extraction review")
    row.parse_status = "Reviewed"
    event(session, v, "document", row.id, "resume_reviewed", candidate_id=candidate_id,
          application_id=row.application_id)
    session.commit()
    session.refresh(row)
    return document_data(row)


@router.post("/candidates/{candidate_id}/documents/{document_id}/delete")
def remove_document(candidate_id: int, document_id: int, body: NoteInput, session: DB, v: Actor):
    require(v.role == "Admin")
    lock_tenant(session, v)
    one(session, candidate_scope(v), Candidate, candidate_id, lock=True)
    row = one(session, scope(CandidateDocument, v).where(CandidateDocument.candidate_id == candidate_id),
              CandidateDocument, document_id, lock=True)
    try:
        PrivateFiles().delete(row.object_key)
    except HTTPException:
        raise
    except Exception:
        raise storage_failure() from None
    event(session, v, "document", row.id, "document_deleted", candidate_id=candidate_id,
          application_id=row.application_id, changes={"reason_recorded": bool(body.text)})
    session.delete(row)
    session.commit()
    return {"deleted": True}


@router.get("/retention")
def retention(session: DB, v: Actor):
    require(v.role == "Admin")
    eligible = scope(Candidate, v).where(Candidate.purge_pending == True)  # noqa: E712
    if v.settings.retention_days:
        from .workflow import as_utc
        cutoff = utcnow() - timedelta(days=v.settings.retention_days)
        for_candidate = scope(Application, v).with_only_columns(Application.candidate_id).where(
            (Application.updated_at > cutoff) | Application.stage.notin_(["Rejected", "Offer Declined"]),
        )
        eligible = scope(Candidate, v).where(
            (Candidate.purge_pending == True) | ((Candidate.updated_at <= as_utc(cutoff)) & Candidate.id.notin_(for_candidate)),  # noqa: E712
        )
    return [{"id": row.id, "name": row.name, "pending": row.purge_pending}
            for row in session.exec(eligible.order_by(Candidate.updated_at).limit(100))]


@router.post("/candidates/{candidate_id}/purge")
def purge(candidate_id: int, body: NoteInput, session: DB, v: Actor):
    require(v.role == "Admin")
    lock_tenant(session, v)
    candidate = one(session, scope(Candidate, v), Candidate, candidate_id, lock=True)
    apps = session.exec(scope(Application, v).where(Application.candidate_id == candidate_id).with_for_update()).all()
    if any(app.stage == "Joined" for app in apps):
        raise HTTPException(409, "Preserve joined candidates for the employee record handoff")
    if any(app.stage not in {"Rejected", "Offer Declined"} for app in apps):
        raise HTTPException(409, "Close the candidate's active applications before deletion")
    candidate.purge_pending = True
    session.commit()

    lock_tenant(session, v)
    one(session, scope(Candidate, v), Candidate, candidate_id, lock=True)
    documents = session.exec(scope(CandidateDocument, v).where(CandidateDocument.candidate_id == candidate_id)).all()
    if documents:
        try:
            store = PrivateFiles()
            for document in documents:
                store.delete(document.object_key)
        except HTTPException:
            raise
        except Exception:
            raise storage_failure() from None

    application_ids = scope(Application, v).where(Application.candidate_id == candidate_id).with_only_columns(Application.id)
    interview_ids = scope(Interview, v).where(Interview.application_id.in_(application_ids)).with_only_columns(Interview.id)
    for model, condition in [
        (Feedback, Feedback.interview_id.in_(interview_ids)), (InterviewPanel, InterviewPanel.interview_id.in_(interview_ids)),
        (Interview, Interview.application_id.in_(application_ids)), (Offer, Offer.application_id.in_(application_ids)),
        (JoiningHandoff, JoiningHandoff.application_id.in_(application_ids)),
        (CandidateDocument, CandidateDocument.candidate_id == candidate_id),
        (Activity, Activity.candidate_id == candidate_id), (Application, Application.candidate_id == candidate_id),
        (Candidate, Candidate.id == candidate_id),
    ]:
        session.execute(delete(model).where(model.tenant_id == v.tenant_id, condition).execution_options(synchronize_session=False))
    event(session, v, "retention", candidate_id, "candidate_purged", changes={"reason_recorded": bool(body.text)})
    session.commit()
    return {"purged": True}
