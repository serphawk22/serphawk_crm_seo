"""Performance reviews, separation, clearance, and HR reporting."""
from collections import Counter
from datetime import date, timedelta
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import Column, JSON, UniqueConstraint
from sqlmodel import Field as ColumnField

from addons.recruitment.models import TenantRecord, utcnow
from addons.recruitment.schemas import Name, Notes, Tags

from .access import Actor, DB, audit, employee_visible, employees_visible, get_record, internal_user, lock_company, notify, require, scoped
from .models import Employee, EmployeeChange, EmployeeDocument, OnboardingTask
from .routes import dump, router, today
from .timeoff import AttendanceDay, Holiday, LeaveRequest, attendance_data, employee_schedule, is_reviewer, range_check
from .payroll import PayrollRun


class PerformanceCycle(TenantRecord, table=True):
    __tablename__ = "hrms_performance_cycles"

    name: str
    starts_on: date
    ends_on: date
    competencies: list = ColumnField(sa_column=Column(JSON, nullable=False))


class PerformanceReview(TenantRecord, table=True):
    __tablename__ = "hrms_performance_reviews"
    __table_args__ = (UniqueConstraint("tenant_id", "employee_id", "cycle_id"),)

    employee_id: int = ColumnField(foreign_key="hrms_employees.id", index=True)
    cycle_id: int = ColumnField(foreign_key="hrms_performance_cycles.id")
    goals: list = ColumnField(sa_column=Column(JSON, nullable=False))
    self_assessment: dict = ColumnField(default_factory=dict, sa_column=Column(JSON, nullable=False))
    manager_assessment: dict = ColumnField(default_factory=dict, sa_column=Column(JSON, nullable=False))
    status: str = "Goals"
    acknowledgement: str = ""


class Separation(TenantRecord, table=True):
    __tablename__ = "hrms_separations"

    employee_id: int = ColumnField(foreign_key="hrms_employees.id", index=True)
    submitted_on: date
    last_day: date
    kind: str
    reason: str
    status: str = "Pending manager"
    exit_date: date | None = None
    rehire_eligible: bool | None = None
    exit_interview: str = ""
    final_settlement: str = ""


class Clearance(TenantRecord, table=True):
    __tablename__ = "hrms_clearance"

    case_id: int = ColumnField(foreign_key="hrms_separations.id", index=True)
    owner_id: int = ColumnField(index=True)
    category: str
    title: str
    due_on: date
    completed: bool = False
    notes: str = ""


class CycleInput(BaseModel):
    name: Name
    starts_on: date
    ends_on: date
    competencies: Tags


class Goal(BaseModel):
    title: Name
    target: Name
    progress: int = Field(default=0, ge=0, le=100)


class GoalsInput(BaseModel):
    employee_id: int
    cycle_id: int
    goals: list[Goal] = Field(min_length=1, max_length=20)


class ReviewInput(BaseModel):
    action: Literal["Self assessment", "Manager assessment", "Moderate", "Acknowledge"]
    rating: int | None = Field(default=None, ge=1, le=5)
    competencies: dict[Name, int] = Field(default_factory=dict, max_length=60)
    comments: Notes = ""
    achievements: Notes = ""
    improvement: Notes = ""
    development_plan: Notes = ""


class ExitInput(BaseModel):
    employee_id: int
    last_day: date
    kind: Literal["Resignation", "Separation"]
    reason: Name


class ExitDecision(BaseModel):
    action: Literal["Approve", "Reject", "Complete"]
    notes: Notes = ""
    exit_date: date | None = None
    rehire_eligible: bool | None = None
    exit_interview: Notes = ""
    final_settlement: Notes = ""


class ClearanceInput(BaseModel):
    owner_id: int
    category: Literal["HR", "IT", "Finance", "Admin", "Handover", "Asset return", "Access revocation", "Documents"]
    title: Name
    due_on: date


class ClearanceUpdate(BaseModel):
    completed: bool
    notes: Notes = ""


@router.get("/performance/cycles")
def cycles(session: DB, v: Actor):
    return [dump(row) for row in session.exec(scoped(PerformanceCycle, v).order_by(PerformanceCycle.ends_on.desc()).limit(100))]


@router.post("/performance/cycles", status_code=201)
def add_cycle(body: CycleInput, session: DB, v: Actor):
    require(v.hr)
    range_check(body.starts_on, body.ends_on)
    if not body.competencies:
        raise HTTPException(422, "Enter at least one competency")
    row = PerformanceCycle(tenant_id=v.tenant_id, **body.model_dump())
    session.add(row)
    session.flush()
    audit(session, v, "performance_cycle_created", row.id)
    result = dump(row)
    session.commit()
    return result


def review_record(row, v):
    result = dump(row)
    if v.employee_id == row.employee_id and row.status not in {"Moderated", "Acknowledged"}:
        result.pop("manager_assessment", None)
    return result


@router.get("/performance/reviews")
def reviews(session: DB, v: Actor):
    employee_ids = employees_visible(v).with_only_columns(Employee.id)
    return [review_record(row, v) for row in session.exec(scoped(PerformanceReview, v).where(
        PerformanceReview.employee_id.in_(employee_ids)).order_by(PerformanceReview.id.desc()).limit(150))]


@router.put("/performance/goals")
def save_goals(body: GoalsInput, session: DB, v: Actor):
    lock_company(session, v)
    employee = employee_visible(session, v, body.employee_id)
    require(employee.id == v.employee_id or is_reviewer(v, employee))
    get_record(session, v, PerformanceCycle, body.cycle_id)
    row = session.exec(scoped(PerformanceReview, v).where(PerformanceReview.employee_id == employee.id,
                             PerformanceReview.cycle_id == body.cycle_id).with_for_update()).first()
    if row and row.status != "Goals":
        raise HTTPException(409, "Goals are locked once the review is submitted")
    if not row:
        row = PerformanceReview(tenant_id=v.tenant_id, employee_id=employee.id, cycle_id=body.cycle_id)
        session.add(row)
    row.goals = [goal.model_dump() for goal in body.goals]
    session.flush()
    audit(session, v, "performance_goals_saved", row.id, employee.id)
    result = review_record(row, v)
    session.commit()
    return result


@router.post("/performance/reviews/{review_id}/decision")
def review_decision(review_id: int, body: ReviewInput, session: DB, v: Actor):
    row = get_record(session, v, PerformanceReview, review_id, lock=True)
    employee = employee_visible(session, v, row.employee_id)
    own = employee.id == v.employee_id
    cycle = get_record(session, v, PerformanceCycle, row.cycle_id)
    if body.action in {"Self assessment", "Manager assessment"}:
        if body.rating is None or set(body.competencies) != set(cycle.competencies) or any(
            rating not in range(1, 6) for rating in body.competencies.values()
        ):
            raise HTTPException(422, "Enter an overall rating and a 1–5 rating for every competency")
    evaluation = body.model_dump(exclude={"action"})
    if body.action == "Self assessment" and row.status == "Goals":
        require(own)
        row.status, row.self_assessment = "Self submitted", evaluation
    elif body.action == "Manager assessment" and row.status == "Self submitted":
        require(not own and is_reviewer(v, employee))
        row.status, row.manager_assessment = "Manager submitted", evaluation
    elif body.action == "Moderate" and row.status == "Manager submitted":
        require(v.hr and not own)
        row.status = "Moderated"
    elif body.action == "Acknowledge" and row.status == "Moderated":
        require(own)
        row.status, row.acknowledgement = "Acknowledged", body.comments
    else:
        raise HTTPException(409, "This review does not accept that action")
    audit(session, v, "performance_review_advanced", row.id, employee.id, status=row.status,
          moderation_notes=body.comments if body.action == "Moderate" else "")
    result = review_record(row, v)
    session.commit()
    return result


def exit_record(row, v):
    data = dump(row)
    if not v.hr:
        data.pop("final_settlement", None)
        data.pop("exit_interview", None)
    return data


@router.get("/separations")
def exits(session: DB, v: Actor):
    return [exit_record(row, v) for row in session.exec(scoped(Separation, v).where(
        Separation.employee_id.in_(employees_visible(v).with_only_columns(Employee.id)),
    ).order_by(Separation.id.desc()).limit(150))]


@router.post("/separations", status_code=201)
def request_exit(body: ExitInput, session: DB, v: Actor):
    lock_company(session, v)
    employee = employee_visible(session, v, body.employee_id)
    require(v.hr or (v.employee_id == employee.id and body.kind == "Resignation"))
    if employee.status == "Exited" or body.last_day < max(employee.joined_on, today(v)):
        raise HTTPException(422, "Choose a last working day within active employment")
    if session.exec(scoped(Separation, v).where(Separation.employee_id == employee.id,
                       Separation.status.notin_(["Rejected", "Complete"]))).first():
        raise HTTPException(409, "This employee already has an open separation")
    row = Separation(tenant_id=v.tenant_id, submitted_on=today(v),
                     status="Pending manager" if employee.manager_id else "Pending HR", **body.model_dump())
    session.add(row)
    session.flush()
    audit(session, v, "separation_requested", row.id, employee.id)
    result = exit_record(row, v)
    session.commit()
    return result


@router.post("/separations/{case_id}/decision")
def exit_decision(case_id: int, body: ExitDecision, session: DB, v: Actor):
    lock_company(session, v)
    row = get_record(session, v, Separation, case_id, lock=True)
    employee = employee_visible(session, v, row.employee_id)
    require(employee.id != v.employee_id)
    if row.status in {"Pending manager", "Pending HR"} and body.action in {"Approve", "Reject"}:
        require(v.employee_id is not None and v.employee_id == employee.manager_id if row.status == "Pending manager" else v.hr)
        if body.action == "Reject" and not body.notes:
            raise HTTPException(422, "Enter a rejection reason")
        row.status = "Rejected" if body.action == "Reject" else "Pending HR" if row.status == "Pending manager" else "Clearance"
        if row.status == "Clearance":
            employee.status = "Notice Period"
    elif row.status == "Clearance" and body.action == "Complete":
        require(v.hr)
        if not body.exit_date or body.exit_date != row.last_day or body.exit_date > today(v) or body.rehire_eligible is None:
            raise HTTPException(422, "Record the approved last working day and the rehire decision")
        tasks = session.exec(scoped(Clearance, v).where(Clearance.case_id == row.id)).all()
        if not tasks or any(not task.completed for task in tasks) or not any(task.category == "Access revocation" for task in tasks):
            raise HTTPException(409, "Complete clearance, including the access-revocation item, before exit")
        row.status, row.exit_date, employee.status = "Complete", body.exit_date, "Exited"
        row.rehire_eligible, row.exit_interview, row.final_settlement = body.rehire_eligible, body.exit_interview, body.final_settlement
    else:
        raise HTTPException(409, "This separation does not accept that decision")
    audit(session, v, "separation_decided", row.id, employee.id, status=row.status, notes=body.notes)
    result = exit_record(row, v)
    session.commit()
    return result


@router.get("/clearance")
def clearance(session: DB, v: Actor):
    from sqlalchemy import or_
    cases = scoped(Separation, v).where(Separation.employee_id.in_(employees_visible(v).with_only_columns(Employee.id)))
    query = scoped(Clearance, v).where(or_(Clearance.case_id.in_(cases.with_only_columns(Separation.id)),
                                            Clearance.owner_id == v.user_id))
    return [dump(row) for row in session.exec(query.order_by(Clearance.due_on).limit(200))]


@router.post("/separations/{case_id}/clearance", status_code=201)
def add_clearance(case_id: int, body: ClearanceInput, session: DB, v: Actor):
    require(v.hr)
    row = get_record(session, v, Separation, case_id, lock=True)
    if row.status != "Clearance":
        raise HTTPException(409, "Approve separation before assigning clearance")
    internal_user(session, v, body.owner_id)
    task = Clearance(tenant_id=v.tenant_id, case_id=case_id, **body.model_dump())
    session.add(task)
    session.flush()
    audit(session, v, "clearance_assigned", task.id, row.employee_id)
    notify(session, v, task.owner_id, "Clearance item assigned", f"A clearance item is due {task.due_on}.", "exit")
    result = dump(task)
    session.commit()
    return result


@router.patch("/clearance/{task_id}")
def update_clearance(task_id: int, body: ClearanceUpdate, session: DB, v: Actor):
    task = get_record(session, v, Clearance, task_id)
    require(v.hr or task.owner_id == v.user_id)
    row = get_record(session, v, Separation, task.case_id, lock=True)
    if row.status != "Clearance":
        raise HTTPException(409, "Clearance is closed")
    task.completed, task.notes = body.completed, body.notes
    audit(session, v, "clearance_recorded", task.id, row.employee_id, completed=task.completed)
    result = dump(task)
    session.commit()
    return result


@router.get("/dashboard")
def dashboard(session: DB, v: Actor, start: date, end: date):
    range_check(start, end)
    people_query = employees_visible(v)
    ids = people_query.with_only_columns(Employee.id)
    people = session.exec(people_query.limit(2001)).all()
    if len(people) > 2000:
        raise HTTPException(422, "Headcount exceeds the dashboard report limit")
    tasks = session.exec(scoped(OnboardingTask, v).where(OnboardingTask.employee_id.in_(ids))).all()
    attendance = session.exec(scoped(AttendanceDay, v).where(AttendanceDay.employee_id.in_(ids),
                             AttendanceDay.day >= start, AttendanceDay.day <= end).limit(10001)).all()
    if len(attendance) > 10000:
        raise HTTPException(422, "Narrow the attendance report dates")
    attendance_summary = [attendance_data(row) for row in attendance]
    leave = session.exec(scoped(LeaveRequest, v).where(LeaveRequest.employee_id.in_(ids),
                            LeaveRequest.starts_on <= end, LeaveRequest.ends_on >= start)).all()
    performance = list(session.exec(scoped(PerformanceReview, v).where(PerformanceReview.employee_id.in_(ids))))
    changes = list(session.exec(scoped(EmployeeChange, v).where(EmployeeChange.employee_id.in_(ids),
                              EmployeeChange.effective_on >= start, EmployeeChange.effective_on <= end)))
    cases = list(session.exec(scoped(Separation, v).where(Separation.employee_id.in_(ids))))
    case_ids = [record.id for record in cases]
    clearance = list(session.exec(scoped(Clearance, v).where(Clearance.case_id.in_(case_ids))))
    expiry = len([row for row in session.exec(scoped(EmployeeDocument, v).where(
        EmployeeDocument.employee_id.in_(ids), EmployeeDocument.expires_on >= start, EmployeeDocument.expires_on <= end,
    )) if row.category != "Bank details" or v.payroll or row.employee_id == v.employee_id]) if v.hr else 0
    working = [person for person in people if person.status != "Exited"]
    elapsed = min(end, today(v) - timedelta(days=1))
    non_workdays = {row.day for row in session.exec(scoped(Holiday, v).where(Holiday.day >= start, Holiday.day <= elapsed))}
    recorded = {(row.employee_id, row.day) for row in attendance if row.punches}
    excused = {(row.employee_id, day) for row in leave if row.status == "Approved" for day in row.working_dates}
    exited = {row.employee_id: row.exit_date for row in cases if row.exit_date}
    absences = 0
    for employee in people:
        if employee.status in {"Pre-joining", "Suspended"}:
            continue
        schedule = employee_schedule(session, v, employee)
        if not schedule.get("starts"):
            continue
        first = max(employee.joined_on, start)
        last = min(elapsed, exited.get(employee.id, elapsed))
        for index in range(max(0, (last - first).days + 1)):
            day = first + timedelta(days=index)
            if (day.weekday() in schedule["weekdays"] and day not in non_workdays and
                (employee.id, day) not in recorded and (employee.id, day.isoformat()) not in excused):
                absences += 1
    onboarding_total = Counter(row.employee_id for row in tasks)
    onboarding_complete = Counter(row.employee_id for row in tasks if row.completed_at)
    departed = sum(bool(row.exit_date and start <= row.exit_date <= end) for row in cases)
    period_start_headcount = sum(row.joined_on < start and exited.get(row.id, start) >= start for row in people)
    return {
        "headcount": len(working), "status": Counter(person.status for person in people),
        "department": Counter(person.department_id for person in working),
        "designation": Counter(person.designation_id for person in working),
        "location": Counter(person.location_id for person in working),
        "joiners": sum(start <= row.joined_on <= end for row in people),
        "probations_due": sum(bool(row.probation_ends_on and start <= row.probation_ends_on <= end) for row in working),
        "completed_exits": departed,
        "attrition_percent": round(100 * departed / period_start_headcount, 1) if period_start_headcount else None,
        "completed_onboardings": sum(onboarding_complete[employee_id] == count for employee_id, count in onboarding_total.items()),
        "overdue_onboarding_tasks": sum(task.due_on < today(v) and not task.completed_at for task in tasks),
        "onboarding_completed_tasks": sum(bool(row.completed_at) for row in tasks),
        "onboarding_open_tasks": sum(not row.completed_at for row in tasks),
        "document_expiries": expiry,
        "absent_days": absences,
        "incomplete_punches": sum(row["incomplete"] for row in attendance_summary),
        "attendance_exceptions": sum(bool(row["late_minutes"] or row["early_minutes"] or row["incomplete"]) for row in attendance_summary),
        "overtime_minutes": sum(row["overtime_minutes"] for row in attendance_summary),
        "approved_leave_days": sum(start.isoformat() <= day <= end.isoformat() for row in leave
                                  if row.status == "Approved" for day in row.working_dates),
        "performance_status": Counter(row.status for row in performance),
        "employee_change_status": Counter(row.status for row in changes),
        "exit_pipeline": Counter(row.status for row in cases),
        "open_clearance_tasks": sum(not row.completed for row in clearance),
        **({"payroll_status": Counter(run.status for run in session.exec(scoped(PayrollRun, v).where(
            PayrollRun.starts_on <= end, PayrollRun.ends_on >= start)))} if v.payroll else {}),
    }
