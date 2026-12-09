# Employee HRMS

Enable **Employee HRMS** under SuperAdmin → Clients → Configure → Modules, then use a signed-in company account at `/hrms`. The add-on is off for tenants without the entitlement. Company Admins grant HR Manager or Payroll access in the Administration view. Link each employee's existing internal CRM login in the employee record to enable self-service. A linked employee can manage their direct reports when assigned as their reporting manager.

## Employee lifecycle

- Import a confirmed joining from Recruitment or create an existing employee. Organization masters include departments, designations, locations, employment types, legal entities and cost centres. The conversion retains the Phase 1 records.
- Assign onboarding tasks and document verification. Files use private storage through the same GCS credentials and bucket configured for Recruitment, with a separate `hrms/` prefix. The Docker API uses the existing private volume for local files. Bank documents are restricted to the employee, Payroll and Admin.
- Configure web attendance schedules, holidays, leave approval routes, and leave credits. Web punches store times and do not capture a location. Leave accrual, carry-forward, encashment and adjustments are posted as reviewed ledger transactions using a period reference. Compare a new policy with company rules before posting balances.
- Define review cycles and measurable goals, collect employee and manager assessments, then moderate and acknowledge the review. Employee changes require separate approval and an explicit apply action on or after their effective date.
- Apply notice and clearance through Separation. Completing the case closes HRMS access for the linked employee. Use the assigned access-revocation task to handle access to other company systems and the wider CRM under the company's offboarding policy.

## Reviewed payroll

Use approved effective-dated salary structures and enter approved variable pay, reimbursements and extra deductions in a pay run. The run captures approved leave and attendance, overtime, loss-of-pay days, and every input used for the payslip. The system adds earnings and subtracts explicit deductions. Finance supplies approved deductions and any proration amounts under its policy. Split a run at a salary change falling within a period. A separate approver releases the run and makes PDFs available to employees.

Statutory calculations, filings, provider integrations and actual disbursements require confirmed policies and a separate implementation. No live credentials are included in this module. Verify GCS permissions and retention, leave balances, employment effective dates, and payroll approvals with sample records before enabling a live workspace.
