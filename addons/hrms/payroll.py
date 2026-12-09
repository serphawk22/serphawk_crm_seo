"""Reviewed payroll from explicit earnings and deductions. All amounts are decimal."""
from datetime import date
from decimal import Decimal
from io import BytesIO
from typing import Annotated, Literal

from fastapi import HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import Column, Index, JSON, text, UniqueConstraint
from sqlmodel import Field as ColumnField

from addons.recruitment.models import TenantRecord
from addons.recruitment.schemas import Name, Notes
from .access import Actor, DB, audit, get_record, lock_company, require, scoped
from .models import Employee
from .routes import dump, router
from .timeoff import AttendanceDay, LeaveRequest, LeaveType, attendance_data, range_check

Money = Annotated[Decimal, Field(ge=0, le=Decimal("100000000000"), decimal_places=2)]
Currency = Annotated[str, Field(pattern=r"^[A-Z]{3}$")]


class SalaryStructure(TenantRecord, table=True):
    __tablename__ = "hrms_salary_structures"
    __table_args__ = (UniqueConstraint("tenant_id", "employee_id", "effective_on"),)

    employee_id: int = ColumnField(foreign_key="hrms_employees.id", index=True)
    effective_on: date
    components: dict = ColumnField(sa_column=Column(JSON, nullable=False))
    requested_by: int
    approved_by: int | None = None
    status: str = "Pending"


class PayrollRun(TenantRecord, table=True):
    __tablename__ = "hrms_payroll_runs"
    __table_args__ = (
        Index("ix_hrms_payroll_active_period", "tenant_id", "starts_on", "ends_on", unique=True,
              postgresql_where=text("status <> 'Cancelled'"), sqlite_where=text("status <> 'Cancelled'")),
    )

    starts_on: date
    ends_on: date
    name: str
    created_by: int
    status: str = "Draft"
    reviewed_by: int | None = None
    approved_by: int | None = None


class Payslip(TenantRecord, table=True):
    __tablename__ = "hrms_payslips"
    __table_args__ = (UniqueConstraint("tenant_id", "run_id", "employee_id"),)

    employee_id: int = ColumnField(foreign_key="hrms_employees.id", index=True)
    run_id: int = ColumnField(foreign_key="hrms_payroll_runs.id", index=True)
    currency: str
    gross: Decimal = ColumnField(max_digits=18, decimal_places=2)
    deductions: Decimal = ColumnField(max_digits=18, decimal_places=2)
    net: Decimal = ColumnField(max_digits=18, decimal_places=2)
    snapshot: dict = ColumnField(sa_column=Column(JSON, nullable=False))


class SalaryInput(BaseModel):
    effective_on: date
    currency: Currency
    earnings: dict[Name, Money] = Field(min_length=1, max_length=40)
    deductions: dict[Name, Money] = Field(default_factory=dict, max_length=40)
    contributions: dict[Name, Money] = Field(default_factory=dict, max_length=40)


class PeriodInput(BaseModel):
    name: Name
    starts_on: date
    ends_on: date


class LineInput(BaseModel):
    employee_id: int
    adjustments: dict[Name, Money] = Field(default_factory=dict, max_length=40)
    deductions: dict[Name, Money] = Field(default_factory=dict, max_length=40)
    notes: Notes = ""


class RunDecision(BaseModel):
    decision: Literal["Review", "Approve", "Return to Draft", "Cancel Draft"]
    notes: Notes = ""


@router.get("/employees/{employee_id}/salary")
def salary(employee_id: int, session: DB, v: Actor):
    require(v.payroll)
    get_record(session, v, Employee, employee_id)
    result = [dump(row) for row in session.exec(scoped(SalaryStructure, v).where(SalaryStructure.employee_id == employee_id)
                                                  .order_by(SalaryStructure.effective_on.desc()))]
    audit(session, v, "salary_viewed", employee_id, employee_id)
    session.commit()
    return result


@router.post("/employees/{employee_id}/salary", status_code=201)
def set_salary(employee_id: int, body: SalaryInput, session: DB, v: Actor):
    require(v.payroll)
    lock_company(session, v)
    employee = get_record(session, v, Employee, employee_id)
    if body.effective_on < employee.joined_on:
        raise HTTPException(422, "Salary cannot start before joining")
    effective = session.exec(scoped(SalaryStructure, v).where(
        SalaryStructure.employee_id == employee_id, SalaryStructure.effective_on == body.effective_on,
    )).first()
    if effective:
        raise HTTPException(409, "A salary structure already exists for this date")
    row = SalaryStructure(tenant_id=v.tenant_id, employee_id=employee_id, effective_on=body.effective_on,
                          components=body.model_dump(mode="json", exclude={"effective_on"}), requested_by=v.user_id)
    session.add(row)
    session.flush()
    audit(session, v, "salary_structure_recorded", row.id, employee_id, effective_on=body.effective_on)
    result = dump(row)
    session.commit()
    return result


@router.post("/employees/{employee_id}/salary/{salary_id}/approve")
def approve_salary(employee_id: int, salary_id: int, session: DB, v: Actor):
    require(v.payroll)
    row = get_record(session, v, SalaryStructure, salary_id, lock=True)
    if row.employee_id != employee_id:
        raise HTTPException(404, "HRMS record not found")
    require(row.requested_by != v.user_id, "Salary approval requires a different reviewer")
    if row.status != "Approved":
        row.status = "Approved"
        row.approved_by = v.user_id
        audit(session, v, "salary_structure_approved", row.id, employee_id)
    result = dump(row)
    session.commit()
    return result


@router.get("/payroll")
def payroll_runs(session: DB, v: Actor):
    require(v.payroll)
    return [dump(row) for row in session.exec(scoped(PayrollRun, v).order_by(PayrollRun.ends_on.desc()).limit(150))]


@router.post("/payroll", status_code=201)
def create_run(body: PeriodInput, session: DB, v: Actor):
    require(v.payroll)
    range_check(body.starts_on, body.ends_on)
    lock_company(session, v)
    if session.exec(scoped(PayrollRun, v).where(PayrollRun.status != "Cancelled", PayrollRun.starts_on <= body.ends_on, PayrollRun.ends_on >= body.starts_on)).first():
        raise HTTPException(409, "An existing payroll run overlaps this period")
    row = PayrollRun(tenant_id=v.tenant_id, created_by=v.user_id, **body.model_dump())
    session.add(row)
    session.flush()
    audit(session, v, "payroll_created", row.id)
    result = dump(row)
    session.commit()
    return result


@router.get("/payroll/employees")
def payroll_employees(session: DB, v: Actor):
    require(v.payroll)
    return [{"id": row.id, "name": row.name, "employee_code": row.employee_code}
            for row in session.exec(scoped(Employee, v).order_by(Employee.name).limit(1000))]


@router.get("/payroll/{run_id}")
def payroll_details(run_id: int, session: DB, v: Actor):
    require(v.payroll)
    row = get_record(session, v, PayrollRun, run_id)
    lines = [dump(item) for item in session.exec(scoped(Payslip, v).where(Payslip.run_id == run_id))]
    totals = {}
    for line in lines:
        totals[line["currency"]] = totals.get(line["currency"], Decimal("0")) + Decimal(line["net"])
    audit(session, v, "payroll_viewed", row.id)
    result = {**dump(row), "lines": lines, "net_by_currency": totals}
    session.commit()
    return result


def component_total(parts):
    return sum((Decimal(str(value)) for value in parts.values()), Decimal("0"))


@router.put("/payroll/{run_id}/lines")
def prepare_line(run_id: int, body: LineInput, session: DB, v: Actor):
    require(v.payroll)
    run = get_record(session, v, PayrollRun, run_id, lock=True)
    if run.status != "Draft":
        raise HTTPException(409, "Payroll inputs are editable only in draft")
    employee = get_record(session, v, Employee, body.employee_id)
    if employee.status == "Pre-joining" or employee.joined_on > run.ends_on:
        raise HTTPException(422, "The employee has not joined in this period")
    if employee.status == "Exited":
        from .lifecycle import Separation
        exit_case = session.exec(scoped(Separation, v).where(
            Separation.employee_id == employee.id, Separation.status == "Complete",
        ).order_by(Separation.exit_date.desc())).first()
        if not exit_case or exit_case.exit_date < run.starts_on:
            raise HTTPException(422, "The employee exited before this period")
    terms = session.exec(scoped(SalaryStructure, v).where(
        SalaryStructure.employee_id == employee.id, SalaryStructure.status == "Approved",
        SalaryStructure.effective_on <= run.ends_on,
    ).order_by(SalaryStructure.effective_on.desc())).first()
    if not terms:
        raise HTTPException(422, "An approved salary structure is required for the payroll period")
    if run.starts_on < terms.effective_on and employee.joined_on <= run.starts_on:
        raise HTTPException(409, "Split the pay period at this salary change before calculating payroll")
    attendance = [attendance_data(row) for row in session.exec(scoped(AttendanceDay, v).where(
        AttendanceDay.employee_id == employee.id, AttendanceDay.day >= run.starts_on, AttendanceDay.day <= run.ends_on,
    ))]
    if any(day["incomplete"] for day in attendance):
        raise HTTPException(409, "Resolve incomplete attendance before preparing payroll")
    leave = session.exec(scoped(LeaveRequest, v).where(
        LeaveRequest.employee_id == employee.id, LeaveRequest.status == "Approved",
        LeaveRequest.starts_on <= run.ends_on, LeaveRequest.ends_on >= run.starts_on,
    )).all()
    leave_totals = {"paid_leave_days": 0, "loss_of_pay_days": 0}
    for item in leave:
        policy = get_record(session, v, LeaveType, item.type_id)
        count = sum(run.starts_on.isoformat() <= day <= run.ends_on.isoformat() for day in item.working_dates)
        leave_totals["paid_leave_days" if policy.paid else "loss_of_pay_days"] += count
    snapshot = {
        "employee_code": employee.employee_code, "employee_name": employee.name,
        "base": terms.components, "salary_structure_id": terms.id, **body.model_dump(mode="json", exclude={"employee_id"}),
        "work_minutes": sum(day["work_minutes"] for day in attendance),
        "overtime_minutes": sum(day["overtime_minutes"] for day in attendance), **leave_totals,
    }
    gross = component_total(terms.components["earnings"]) + component_total(snapshot["adjustments"])
    deductions = component_total(terms.components["deductions"]) + component_total(snapshot["deductions"])
    if deductions > gross:
        raise HTTPException(422, "Deductions cannot exceed gross pay")
    line = session.exec(scoped(Payslip, v).where(Payslip.run_id == run_id, Payslip.employee_id == employee.id)).first()
    if not line:
        line = Payslip(tenant_id=v.tenant_id, run_id=run_id, employee_id=employee.id)
        session.add(line)
    line.sqlmodel_update({"currency": terms.components["currency"], "gross": gross, "deductions": deductions,
                          "net": gross - deductions, "snapshot": snapshot})
    session.flush()
    audit(session, v, "payroll_line_saved", line.id, employee.id, run_id=run_id)
    result = dump(line)
    session.commit()
    return result


@router.post("/payroll/{run_id}/decision")
def payroll_decision(run_id: int, body: RunDecision, session: DB, v: Actor):
    require(v.payroll)
    row = get_record(session, v, PayrollRun, run_id, lock=True)
    if row.status == "Draft" and body.decision == "Review":
        if not session.exec(scoped(Payslip, v).where(Payslip.run_id == run_id)).first():
            raise HTTPException(422, "Add at least one employee payroll line")
        row.status, row.reviewed_by = "Reviewed", v.user_id
    elif row.status == "Reviewed" and body.decision == "Approve":
        require(v.user_id != row.reviewed_by, "Payroll approval requires a different reviewer")
        row.status, row.approved_by = "Approved", v.user_id
    elif row.status == "Reviewed" and body.decision == "Return to Draft" and body.notes:
        row.status, row.reviewed_by = "Draft", None
    elif row.status == "Draft" and body.decision == "Cancel Draft" and body.notes:
        row.status = "Cancelled"
    else:
        raise HTTPException(409, "This payroll run does not accept that decision")
    audit(session, v, "payroll_decided", row.id, status=row.status, notes=body.notes)
    result = dump(row)
    session.commit()
    return result


@router.get("/payslips")
def own_payslips(session: DB, v: Actor):
    require(v.employee_id is not None)
    approved = scoped(PayrollRun, v).where(PayrollRun.status == "Approved").with_only_columns(PayrollRun.id)
    return [dump(row) for row in session.exec(scoped(Payslip, v).where(Payslip.employee_id == v.employee_id,
                                               Payslip.run_id.in_(approved)).order_by(Payslip.id.desc()).limit(100))]


@router.get("/payslips/{payslip_id}/pdf")
def print_payslip(payslip_id: int, session: DB, v: Actor):
    from reportlab.pdfgen import canvas

    slip = get_record(session, v, Payslip, payslip_id)
    require(v.payroll or v.employee_id == slip.employee_id)
    run = get_record(session, v, PayrollRun, slip.run_id)
    if run.status != "Approved":
        raise HTTPException(409, "The payroll run is awaiting approval")
    output = BytesIO()
    pdf = canvas.Canvas(output)
    lines = ["Payslip", slip.snapshot["employee_name"], slip.snapshot["employee_code"],
             f"{run.starts_on} to {run.ends_on}", f"Gross    {slip.currency} {slip.gross:,.2f}",
             f"Deductions    {slip.currency} {slip.deductions:,.2f}", f"Net pay    {slip.currency} {slip.net:,.2f}"]
    for section, amounts in [*[(key.title(), slip.snapshot["base"][key]) for key in ("earnings", "deductions", "contributions")],
                             ("Variable pay and reimbursements", slip.snapshot["adjustments"]),
                             ("Period deductions", slip.snapshot["deductions"])]:
        if amounts:
            lines.extend(["", section, *[f"{name[:62]}    {slip.currency} {Decimal(amount):,.2f}" for name, amount in amounts.items()]])
    y = 790
    for line in lines:
        if y < 55:
            pdf.showPage()
            y = 790
        pdf.drawString(52, y, line)
        y -= 17
    pdf.save()
    audit(session, v, "payslip_downloaded", slip.id, slip.employee_id)
    session.commit()
    return Response(output.getvalue(), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="payslip-{payslip_id}.pdf"', "Cache-Control": "no-store"})
