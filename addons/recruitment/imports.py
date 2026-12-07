"""Recruiter-reviewed candidate spreadsheet import."""
import csv
import io
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from fastapi import File, Form, HTTPException, Response, UploadFile
from pydantic import ValidationError

from .access import event, lock_tenant, require
from .files import FILE_LIMIT
from .routes import Actor, DB, RECRUITERS, duplicate_details, duplicates, phone_key, router, write_candidate
from .schemas import CandidateInput

COLUMNS = (
    "name", "email", "phone", "source", "first_source_date", "location", "current_company", "designation", "experience",
    "education", "skills", "current_ctc", "expected_ctc", "currency", "notice_period", "availability", "referral_details",
    "consent_notes",
)
ROW_LIMIT = 500


def cells(file):
    extension = Path(file.filename or "").suffix.lower()
    if extension not in {".csv", ".xlsx"}:
        raise HTTPException(415, "Upload a CSV or Excel XLSX file")
    contents = file.file.read(FILE_LIMIT + 1)
    if len(contents) > FILE_LIMIT:
        raise HTTPException(413, "Choose a spreadsheet no larger than 4 MB")
    try:
        if extension == ".csv":
            yield from csv.reader(io.StringIO(contents.decode("utf-8-sig")))
        else:
            from openpyxl import load_workbook

            with ZipFile(io.BytesIO(contents)) as archive:
                if len(archive.infolist()) > 200 or sum(item.file_size for item in archive.infolist()) > 20 * 1024 * 1024:
                    raise HTTPException(422, "The expanded spreadsheet exceeds its size limit")
            workbook = load_workbook(io.BytesIO(contents), read_only=True, data_only=False, keep_links=False)
            try:
                yield from workbook.active.iter_rows(max_col=len(COLUMNS) + 1, max_row=ROW_LIMIT + 2, values_only=True)
            finally:
                workbook.close()
    except (UnicodeError, csv.Error, ValueError, KeyError, BadZipFile, OSError):
        raise HTTPException(422, "The spreadsheet could not be opened") from None


def rows(file):
    table = iter(cells(file))
    headers = [str(value or "").strip().lower().replace(" ", "_") for value in next(table, ())]
    while headers and not headers[-1]:
        headers.pop()
    # Internal empty headers would misalign the import. The template supplies a name for every column.
    if "name" not in headers or len(set(headers)) != len(headers) or set(headers) - set(COLUMNS):
        raise HTTPException(422, "Use the candidate import template and include the name column")
    for index, line in enumerate(table, 2):
        if not any(value is not None and str(value).strip() for value in line):
            continue
        if index > ROW_LIMIT + 1:
            raise HTTPException(422, f"Import no more than {ROW_LIMIT} candidates at a time")
        values = {key: value for key, value in zip(headers, line) if value is not None and str(value).strip()}
        if any(str(value).startswith("=") for value in values.values()):
            yield index, None, "Replace formula cells with their values"
            continue
        if "skills" in values:
            values["skills"] = [part.strip() for part in str(values["skills"]).split(";") if part.strip()]
        for field in ("name", "email", "phone"):
            if field in values:
                values[field] = str(values[field])
        try:
            body = CandidateInput.model_validate(values)
            phone_key(body.phone)
            yield index, body, None
        except ValidationError as error:
            yield index, None, "; ".join(f"{'.'.join(map(str, item['loc']))}: {item['msg']}" for item in error.errors())
        except HTTPException as error:
            yield index, None, error.detail


@router.get("/candidate-import/template")
def template(v: Actor):
    require(v.role in RECRUITERS)
    return Response(",".join(COLUMNS) + "\r\n", media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="candidate-import.csv"'})


@router.post("/candidate-import")
def importing(session: DB, v: Actor, file: UploadFile = File(...), commit: bool = Form(False),
              selected: str = Form("")):
    require(v.role in RECRUITERS)
    if len(selected) > 4000:
        raise HTTPException(422, "Too many selected rows")
    try:
        selection = {int(value) for value in selected.split(",") if value.strip()}
    except ValueError:
        raise HTTPException(422, "Invalid row selection") from None
    if commit and not selection:
        raise HTTPException(422, "Select rows from the import preview")
    source = list(rows(file))
    if commit:
        lock_tenant(session, v)
    results, seen, saved = [], set(), 0
    for index, body, error in source:
        if commit and index not in selection:
            continue
        entry = {"row": index, "name": body.name if body else "", "status": "Invalid", "message": error}
        if body:
            keys = {(kind, value) for kind, value in (("email", body.email), ("phone", phone_key(body.phone))) if value}
            matches = duplicates(session, v, body)
            if matches:
                entry.update(status="Duplicate", message=duplicate_details(session, v, matches))
            elif seen & keys:
                entry.update(status="Duplicate", message="Another row has the same contact information")
            else:
                entry.update(status="Ready", message=None)
                if commit:
                    row = write_candidate(session, v, body, locked=True)
                    saved += 1
                    entry.update(status="Imported", candidate_id=row.id)
            seen.update(keys)
        results.append(entry)
    if commit:
        event(session, v, "import", v.tenant_id, "candidates_imported", changes={"count": saved})
        session.commit()
    return {"rows": results, "imported": saved}
