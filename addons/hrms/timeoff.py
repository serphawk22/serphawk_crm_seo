"""Web attendance, correction requests, and approved leave ledger."""
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import Column, JSON, UniqueConstraint
from sqlmodel import Field as ColumnField

from addons.recruitment.models import TenantRecord, utcnow
from addons.recruitment.schemas import Name, Notes
from modules.tenant_settings import get_setting

from .access import Actor, DB, audit, employee_visible, employees_visible, get_record, lock_company, notify, require, scoped
from .models import Employee
from .routes import dump, router, today


class WorkSchedule(TenantRecord, table=True):
    __tablename__ = "hrms_work_schedules"

    name: str
    timezone: str
    starts: str
    ends: str
    weekdays: list = ColumnField(sa_column=Column(JSON, nullable=False))
    grace_minutes: int
    employee_id: int | None = ColumnField(default=None, foreign_key="hrms_employees.id", index=True)
    location_id: int | None = ColumnField(default=None, foreign_key="hrms_organization_units.id", index=True)
    department_id: int | None = ColumnField(default=None, foreign_key="hrms_organization_units.id", index=True)


class Holiday(TenantRecord, table=True):
    __tablename__ = "hrms_holidays"
    __table_args__ = (UniqueConstraint("tenant_id", "day"),)

    day: date
    title: str


class AttendanceDay(TenantRecord, table=True):
    __tablename__ = "hrms_attendance_days"
    __table_args__ = (UniqueConstraint("tenant_id", "employee_id", "day"),)

    employee_id: int = ColumnField(foreign_key="hrms_employees.id", index=True)
    day: date = ColumnField(index=True)
    schedule: dict = ColumnField(sa_column=Column(JSON, nullable=False))
    punches: list = ColumnField(default_factory=list, sa_column=Column(JSON, nullable=False))


class Correction(TenantRecord, table=True):
    __tablename__ = "hrms_attendance_corrections"

    attendance_id: int = ColumnField(foreign_key="hrms_attendance_days.id", index=True)
    employee_id: int = ColumnField(foreign_key="hrms_employees.id", index=True)
    proposed: list = ColumnField(sa_column=Column(JSON, nullable=False))
    original: list = ColumnField(sa_column=Column(JSON, nullable=False))
    reason: str
    status: str = "Pending"
    review_note: str = ""
    reviewed_by: int | None = None


class LeaveType(TenantRecord, table=True):
    __tablename__ = "hrms_leave_types"
    __table_args__ = (UniqueConstraint("tenant_id", "name"),)

    name: str
    paid: bool
    approval: str
    eligibility: list = ColumnField(sa_column=Column(JSON, nullable=False))
    requires_document: bool
    accrual_per_period: Decimal = ColumnField(default=Decimal("0"), max_digits=8, decimal_places=2)
    carry_forward_limit: Decimal = ColumnField(default=Decimal("0"), max_digits=8, decimal_places=2)
    encashment: bool = False
    leave_year_month: int = 1


class LeaveRequest(TenantRecord, table=True):
    __tablename__ = "hrms_leave_requests"

    employee_id: int = ColumnField(foreign_key="hrms_employees.id", index=True)
    type_id: int = ColumnField(foreign_key="hrms_leave_types.id")
    starts_on: date
    ends_on: date
    working_dates: list = ColumnField(sa_column=Column(JSON, nullable=False))
    reason: str
    document_id: int | None = ColumnField(default=None, foreign_key="hrms_documents.id")
    status: str = "Pending"
    manager_approved: bool = False


class LeaveLedger(TenantRecord, table=True):
    __tablename__ = "hrms_leave_ledger"
    __table_args__ = (UniqueConstraint("tenant_id", "employee_id", "type_id", "reference"),)

    employee_id: int = ColumnField(foreign_key="hrms_employees.id", index=True)
    type_id: int = ColumnField(foreign_key="hrms_leave_types.id")
    reference: str
    effective_on: date
    units: Decimal = ColumnField(max_digits=9, decimal_places=2)
    reason: str


class ScheduleInput(BaseModel):
    name: Name
    timezone: Name
    starts: time
    ends: time
    weekdays: set[int] = Field(min_length=1, max_length=7)
    grace_minutes: int = Field(default=0, ge=0, le=120)
    employee_id: int | None = None
    location_id: int | None = None
    department_id: int | None = None

    @model_validator(mode="after")
    def valid_shift(self):
        try:
            ZoneInfo(self.timezone)
        except (KeyError, ValueError) as exc:
            raise ValueError("Enter a valid IANA timezone") from exc
        if self.starts == self.ends or self.starts.tzinfo or self.ends.tzinfo:
            raise ValueError("Enter different shift start and end times without an offset")
        if not self.weekdays <= set(range(7)) or sum(value is not None for value in (
            self.employee_id, self.location_id, self.department_id
        )) > 1:
            raise ValueError("Choose weekdays 0–6 and one schedule assignment")
        return self


class HolidayInput(BaseModel):
    day: date
    title: Name


class PunchInput(BaseModel):
    kind: Literal["In", "Break start", "Break end", "Out"]


class CorrectionInput(BaseModel):
    day: date
    reason: Name
    punches: list[datetime] = Field(min_length=2, max_length=24)


class ReviewInput(BaseModel):
    decision: Literal["Approve", "Reject", "Withdraw", "Cancel"]
    note: Notes = ""


class LeaveTypeInput(BaseModel):
    name: Name
    paid: bool
    approval: Literal["Manager", "HR", "Manager then HR"]
    eligibility: list[int] = Field(default_factory=list, max_length=50)
    requires_document: bool = False
    accrual_per_period: Decimal = Field(default=Decimal("0"), ge=0, le=366, decimal_places=2)
    carry_forward_limit: Decimal = Field(default=Decimal("0"), ge=0, le=366, decimal_places=2)
    encashment: bool = False
    leave_year_month: int = Field(default=1, ge=1, le=12)


class LeaveInput(BaseModel):
    type_id: int
    starts_on: date
    ends_on: date
    reason: Name
    document_id: int | None = None


class CreditInput(BaseModel):
    type_id: int
    reference: Name
    kind: Literal["Grant", "Accrual", "Carry forward", "Encashment", "Adjustment"]
    effective_on: date
    units: Decimal = Field(ge=-366, le=366, decimal_places=2)
    reason: Name


def employee_schedule(session, v, employee):
    candidates = (("employee_id", employee.id), ("department_id", employee.department_id), ("location_id", employee.location_id))
    for field, target in candidates:
        if target is not None:
            found = session.exec(scoped(WorkSchedule, v).where(getattr(WorkSchedule, field) == target)
                                 .order_by(WorkSchedule.id.desc())).first()
            if found:
                return dump(found)
    found = session.exec(scoped(WorkSchedule, v).where(WorkSchedule.employee_id.is_(None),
        WorkSchedule.department_id.is_(None), WorkSchedule.location_id.is_(None)).order_by(WorkSchedule.id.desc())).first()
    return dump(found) if found else {"weekdays": [0, 1, 2, 3, 4], "timezone": get_setting(v.tenant_id, "timezone", "UTC") or "UTC"}


def is_reviewer(v, employee):
    return v.hr or (v.employee_id is not None and employee.manager_id == v.employee_id)


def range_check(start, end):
    if end < start or (end - start).days >= 366:
        raise HTTPException(422, "Choose a date range of at most 366 days")


def tracked_employees(v):
    return employees_visible(v).with_only_columns(Employee.id)


@router.get("/schedules")
def schedules(session: DB, v: Actor):
    require(v.hr)
    return [dump(row) for row in session.exec(scoped(WorkSchedule, v).order_by(WorkSchedule.id.desc()).limit(250))]


@router.post("/schedules", status_code=201)
def create_schedule(body: ScheduleInput, session: DB, v: Actor):
    require(v.hr)
    if body.employee_id:
        get_record(session, v, Employee, body.employee_id)
    from .models import OrganizationUnit
    for unit_id, kind in [(body.location_id, "Location"), (body.department_id, "Department")]:
        if unit_id and get_record(session, v, OrganizationUnit, unit_id).kind != kind:
            raise HTTPException(422, "Select a matching organizational unit")
    row = WorkSchedule(tenant_id=v.tenant_id, **body.model_dump(mode="json"))
    session.add(row)
    session.flush()
    audit(session, v, "schedule_saved", row.id, body.employee_id)
    result = dump(row)
    session.commit()
    return result


@router.get("/holidays")
def holidays(session: DB, v: Actor):
    return [dump(row) for row in session.exec(scoped(Holiday, v).order_by(Holiday.day).limit(500))]


@router.put("/holidays")
def save_holiday(body: HolidayInput, session: DB, v: Actor):
    require(v.hr)
    lock_company(session, v)
    row = session.exec(scoped(Holiday, v).where(Holiday.day == body.day)).first()
    if not row:
        row = Holiday(tenant_id=v.tenant_id, day=body.day)
        session.add(row)
    row.title = body.title
    session.flush()
    audit(session, v, "holiday_saved", row.id)
    result = dump(row)
    session.commit()
    return result


def day_row(session, v, employee, day, schedule):
    row = session.exec(scoped(AttendanceDay, v).where(AttendanceDay.employee_id == employee.id, AttendanceDay.day == day)).first()
    if not row:
        row = AttendanceDay(tenant_id=v.tenant_id, employee_id=employee.id, day=day, schedule=schedule)
        session.add(row)
        session.flush()
    return row


def attendance_data(row):
    punches = row.punches
    result = dump(row)
    result.update(work_minutes=0, break_minutes=0, late_minutes=0, early_minutes=0, overtime_minutes=0,
                  incomplete=bool(punches and punches[-1]["kind"] != "Out"))
    if not punches:
        return result
    timestamps = [datetime.fromisoformat(punch["at"]) for punch in punches]
    result["work_minutes"] = sum(max(0, int((timestamps[i + 1] - timestamps[i]).total_seconds() // 60))
                                 for i in range(len(punches) - 1) if punches[i]["kind"] in {"In", "Break end"})
    result["break_minutes"] = sum(max(0, int((timestamps[i + 1] - timestamps[i]).total_seconds() // 60))
                                  for i in range(len(punches) - 1) if punches[i]["kind"] == "Break start")
    if not row.schedule.get("starts"):
        return result
    zone = ZoneInfo(row.schedule["timezone"])
    start = datetime.combine(row.day, time.fromisoformat(row.schedule["starts"]), tzinfo=zone).astimezone(timezone.utc)
    end = datetime.combine(row.day, time.fromisoformat(row.schedule["ends"]), tzinfo=zone)
    if end <= start:
        end += timedelta(days=1)
    if (timestamps[0] - start).total_seconds() / 60 > row.schedule.get("grace_minutes", 0):
        result["late_minutes"] = int((timestamps[0] - start).total_seconds() // 60)
    if punches[-1]["kind"] == "Out":
        result["early_minutes"] = max(0, int((end - timestamps[-1]).total_seconds() // 60))
        result["overtime_minutes"] = max(0, result["work_minutes"] - int((end - start).total_seconds() // 60))
    return result


@router.post("/attendance/punch")
def punch(body: PunchInput, session: DB, v: Actor):
    require(v.employee_id is not None)
    lock_company(session, v)
    employee = get_record(session, v, Employee, v.employee_id)
    require(employee.status in {"Active", "Probation", "Notice Period"}, "This employee is ineligible for attendance capture")
    schedule = employee_schedule(session, v, employee)
    instant = utcnow()
    local = instant.astimezone(ZoneInfo(schedule["timezone"]))
    day = local.date()
    yesterday = session.exec(scoped(AttendanceDay, v).where(AttendanceDay.employee_id == employee.id,
                             AttendanceDay.day == day - timedelta(days=1))).first()
    overnight = yesterday and yesterday.punches and yesterday.punches[-1]["kind"] != "Out" and (
        yesterday.schedule.get("ends", "") < yesterday.schedule.get("starts", "")
    )
    if overnight and body.kind != "In":
        day, schedule = yesterday.day, yesterday.schedule
    row = day_row(session, v, employee, day, schedule)
    last = row.punches[-1]["kind"] if row.punches else None
    options = {None: {"In"}, "In": {"Break start", "Out"}, "Break start": {"Break end"}, "Break end": {"Break start", "Out"}}
    if body.kind not in options.get(last, set()) or len(row.punches) >= 24:
        raise HTTPException(409, "This punch does not follow the current attendance state")
    row.punches = [*row.punches, {"kind": body.kind, "at": instant.isoformat()}]
    audit(session, v, "attendance_punch", row.id, employee.id, kind=body.kind)
    result = attendance_data(row)
    session.commit()
    return result


@router.get("/attendance")
def list_attendance(session: DB, v: Actor, start: date, end: date, employee_id: int | None = None):
    range_check(start, end)
    query = scoped(AttendanceDay, v).where(AttendanceDay.employee_id.in_(tracked_employees(v)),
                                           AttendanceDay.day >= start, AttendanceDay.day <= end)
    if employee_id:
        query = query.where(AttendanceDay.employee_id == employee_id)
    result = [attendance_data(row) for row in session.exec(query.order_by(AttendanceDay.day.desc()).limit(2001))]
    if len(result) > 2000:
        raise HTTPException(422, "Narrow the date range or select an employee")
    totals = {key: sum(row[key] for row in result) for key in (
        "work_minutes", "break_minutes", "late_minutes", "early_minutes", "overtime_minutes"
    )}
    return {"days": result, "totals": totals}


@router.post("/attendance/corrections", status_code=201)
def request_correction(body: CorrectionInput, session: DB, v: Actor):
    require(v.employee_id is not None)
    lock_company(session, v)
    employee = get_record(session, v, Employee, v.employee_id)
    schedule = employee_schedule(session, v, employee)
    if body.day > today(v) or body.day < employee.joined_on:
        raise HTTPException(422, "Select an attendance date within employment")
    if len(body.punches) % 2 or any(item.utcoffset() is None for item in body.punches):
        raise HTTPException(422, "Provide check-in/out and complete break start/end pairs with offsets")
    if any(after <= before for before, after in zip(body.punches, body.punches[1:])) or (
        body.punches[-1] - body.punches[0] > timedelta(hours=24)
    ) or body.punches[0].astimezone(ZoneInfo(schedule["timezone"])).date() != body.day:
        raise HTTPException(422, "Enter increasing punches beginning on the selected day within 24 hours")
    row = day_row(session, v, employee, body.day, schedule)
    if session.exec(scoped(Correction, v).where(Correction.attendance_id == row.id, Correction.status == "Pending")).first():
        raise HTTPException(409, "An attendance correction is already pending")
    kinds = ["In", *[kind for _ in range((len(body.punches) - 2) // 2) for kind in ("Break start", "Break end")], "Out"]
    proposed = [{"kind": kind, "at": when.astimezone(timezone.utc).isoformat()} for kind, when in zip(kinds, body.punches)]
    request = Correction(tenant_id=v.tenant_id, employee_id=employee.id, attendance_id=row.id, original=row.punches,
                         proposed=proposed, reason=body.reason)
    session.add(request)
    session.flush()
    audit(session, v, "correction_requested", request.id, employee.id)
    result = dump(request)
    session.commit()
    return result


@router.get("/attendance/corrections")
def corrections(session: DB, v: Actor):
    query = scoped(Correction, v).where(Correction.employee_id.in_(tracked_employees(v))).order_by(Correction.id.desc()).limit(200)
    return [dump(row) for row in session.exec(query)]


@router.post("/attendance/corrections/{correction_id}/decision")
def correct_attendance(correction_id: int, body: ReviewInput, session: DB, v: Actor):
    lock_company(session, v)
    request = get_record(session, v, Correction, correction_id, lock=True)
    employee = employee_visible(session, v, request.employee_id)
    require(is_reviewer(v, employee) and employee.id != v.employee_id)
    if request.status != "Pending" or body.decision not in {"Approve", "Reject"}:
        raise HTTPException(409, "Select a decision for a pending correction")
    if not body.note:
        raise HTTPException(422, "Enter a review note")
    row = get_record(session, v, AttendanceDay, request.attendance_id, lock=True)
    if body.decision == "Approve":
        if row.punches != request.original:
            raise HTTPException(409, "The punches have changed since this request")
        row.punches = request.proposed
    request.status = "Approved" if body.decision == "Approve" else "Rejected"
    request.reviewed_by, request.review_note = v.user_id, body.note
    audit(session, v, "correction_decided", request.id, employee.id, decision=request.status)
    notify(session, v, employee.account_id, "Attendance correction reviewed", "Review the decision in Employee HRMS.", "time")
    result = dump(request)
    session.commit()
    return result


def leave_year(day, policy):
    start = date(day.year if day.month >= policy.leave_year_month else day.year - 1, policy.leave_year_month, 1)
    return start, date(start.year + 1, start.month, 1)


def balance(session, v, employee_id, policy, day):
    start, end = leave_year(day, policy)
    entries = session.exec(scoped(LeaveLedger, v).where(LeaveLedger.employee_id == employee_id, LeaveLedger.type_id == policy.id,
                                          LeaveLedger.effective_on >= start, LeaveLedger.effective_on < end))
    return sum((entry.units for entry in entries), Decimal("0"))


@router.get("/leave/types")
def leave_types(session: DB, v: Actor):
    return [dump(row) for row in session.exec(scoped(LeaveType, v).order_by(LeaveType.name).limit(200))]


@router.put("/leave/types")
def save_leave_type(body: LeaveTypeInput, session: DB, v: Actor):
    require(v.hr)
    lock_company(session, v)
    from .models import OrganizationUnit
    for unit_id in body.eligibility:
        if get_record(session, v, OrganizationUnit, unit_id).kind != "Employment type":
            raise HTTPException(422, "Eligibility applies to employment types")
    row = session.exec(scoped(LeaveType, v).where(LeaveType.name == body.name)).first()
    if not row:
        row = LeaveType(tenant_id=v.tenant_id)
        session.add(row)
    row.sqlmodel_update(body.model_dump())
    session.flush()
    audit(session, v, "leave_type_saved", row.id)
    result = dump(row)
    session.commit()
    return result


@router.get("/employees/{employee_id}/leave-balances")
def balances(employee_id: int, session: DB, v: Actor):
    employee_visible(session, v, employee_id)
    return [{"type_id": row.id, "name": row.name, "remaining": str(balance(session, v, employee_id, row, today(v)))}
            for row in session.exec(scoped(LeaveType, v))]


@router.get("/employees/{employee_id}/leave-ledger")
def ledger(employee_id: int, session: DB, v: Actor):
    employee_visible(session, v, employee_id)
    return [dump(row) for row in session.exec(scoped(LeaveLedger, v).where(LeaveLedger.employee_id == employee_id)
                                              .order_by(LeaveLedger.effective_on.desc()).limit(500))]


@router.post("/employees/{employee_id}/leave-ledger", status_code=201)
def credit_leave(employee_id: int, body: CreditInput, session: DB, v: Actor):
    require(v.hr)
    lock_company(session, v)
    get_record(session, v, Employee, employee_id)
    policy = get_record(session, v, LeaveType, body.type_id)
    if (body.kind == "Accrual" and not 0 < body.units <= policy.accrual_per_period) or (
        body.kind == "Carry forward" and not 0 < body.units <= policy.carry_forward_limit
    ) or (body.kind == "Encashment" and (not policy.encashment or body.units >= 0)) or (
        body.kind == "Grant" and body.units <= 0
    ) or not body.units:
        raise HTTPException(422, "The ledger entry does not comply with the leave policy")
    if balance(session, v, employee_id, policy, body.effective_on) + body.units < 0:
        raise HTTPException(409, "This entry would overdraw the leave balance")
    reference = f"{body.kind}:{body.reference}"
    if session.exec(scoped(LeaveLedger, v).where(LeaveLedger.employee_id == employee_id, LeaveLedger.type_id == body.type_id,
                                                LeaveLedger.reference == reference)).first():
        raise HTTPException(409, "This leave ledger reference exists")
    item = LeaveLedger(tenant_id=v.tenant_id, employee_id=employee_id, reference=reference,
                       **body.model_dump(exclude={"kind", "reference"}))
    session.add(item)
    session.flush()
    audit(session, v, "leave_ledger_updated", item.id, employee_id, kind=body.kind)
    result = dump(item)
    session.commit()
    return result


@router.get("/leave/requests")
def leave_requests(session: DB, v: Actor):
    query = scoped(LeaveRequest, v).where(LeaveRequest.employee_id.in_(tracked_employees(v))).order_by(LeaveRequest.id.desc()).limit(250)
    return [dump(row) for row in session.exec(query)]


@router.post("/leave/requests", status_code=201)
def request_leave(body: LeaveInput, session: DB, v: Actor):
    require(v.employee_id is not None)
    lock_company(session, v)
    employee = get_record(session, v, Employee, v.employee_id)
    require(employee.status in {"Active", "Probation", "Notice Period"}, "This employee cannot currently request leave")
    policy = get_record(session, v, LeaveType, body.type_id)
    if policy.eligibility and employee.employment_type_id not in policy.eligibility:
        raise HTTPException(422, "The employee is ineligible for this leave type")
    range_check(body.starts_on, body.ends_on)
    if body.starts_on < employee.joined_on or leave_year(body.starts_on, policy) != leave_year(body.ends_on, policy):
        raise HTTPException(422, "Select leave dates within employment and one leave year")
    if policy.requires_document and not body.document_id:
        raise HTTPException(422, "Attach a supporting document")
    if body.document_id:
        from .models import EmployeeDocument
        document = get_record(session, v, EmployeeDocument, body.document_id)
        if document.employee_id != employee.id or document.category != "Supporting":
            raise HTTPException(422, "Select your own supporting document")
    conflict = session.exec(scoped(LeaveRequest, v).where(
        LeaveRequest.employee_id == employee.id, LeaveRequest.status.in_(["Pending", "Approved"]),
        LeaveRequest.starts_on <= body.ends_on, LeaveRequest.ends_on >= body.starts_on,
    )).first()
    if conflict:
        raise HTTPException(409, "Another request overlaps these dates")
    blocked = {row.day for row in session.exec(scoped(Holiday, v).where(Holiday.day >= body.starts_on, Holiday.day <= body.ends_on))}
    schedule = employee_schedule(session, v, employee)
    dates = [body.starts_on + timedelta(days=n) for n in range((body.ends_on - body.starts_on).days + 1)]
    dates = [day.isoformat() for day in dates if day.weekday() in schedule["weekdays"] and day not in blocked]
    if not dates or balance(session, v, employee.id, policy, body.starts_on) < len(dates):
        raise HTTPException(422, "The request requires working days and sufficient available leave")
    row = LeaveRequest(tenant_id=v.tenant_id, employee_id=employee.id, working_dates=dates, **body.model_dump())
    session.add(row)
    session.flush()
    audit(session, v, "leave_requested", row.id, employee.id)
    result = dump(row)
    session.commit()
    return result


@router.post("/leave/requests/{leave_id}/decision")
def decide_leave(leave_id: int, body: ReviewInput, session: DB, v: Actor):
    lock_company(session, v)
    row = get_record(session, v, LeaveRequest, leave_id, lock=True)
    employee = employee_visible(session, v, row.employee_id)
    policy = get_record(session, v, LeaveType, row.type_id)
    own = v.employee_id == employee.id
    manager = v.employee_id is not None and v.employee_id == employee.manager_id
    review = manager if policy.approval == "Manager" or (policy.approval == "Manager then HR" and not row.manager_approved) else v.hr
    if not body.note:
        raise HTTPException(422, "Enter a decision comment")
    if body.decision == "Withdraw" and row.status == "Pending":
        require(own)
        row.status = "Withdrawn"
    elif body.decision == "Cancel" and row.status == "Approved":
        require(v.hr or manager)
        row.status = "Cancelled"
        session.add(LeaveLedger(tenant_id=v.tenant_id, employee_id=employee.id, type_id=policy.id,
                                effective_on=row.starts_on, reference=f"cancellation:{row.id}", units=len(row.working_dates), reason=body.note))
    elif body.decision in {"Approve", "Reject"} and row.status == "Pending":
        require(not own and review)
        if body.decision == "Reject":
            row.status = "Rejected"
        elif policy.approval == "Manager then HR" and not row.manager_approved:
            row.manager_approved = True
        else:
            units = len(row.working_dates)
            if balance(session, v, employee.id, policy, row.starts_on) < units:
                raise HTTPException(409, "The remaining leave balance is insufficient")
            session.add(LeaveLedger(tenant_id=v.tenant_id, employee_id=employee.id, type_id=policy.id,
                                    effective_on=row.starts_on, reference=f"leave:{row.id}", units=-units, reason=body.note))
            row.status = "Approved"
    else:
        raise HTTPException(409, "The request does not accept this action")
    audit(session, v, "leave_decision", row.id, employee.id, decision=body.decision, note=body.note)
    notify(session, v, employee.account_id, "Leave request updated", "Review the latest decision in Employee HRMS.", "time")
    result = dump(row)
    session.commit()
    return result
