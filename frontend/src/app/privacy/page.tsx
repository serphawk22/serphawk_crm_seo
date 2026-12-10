import type { Metadata } from "next";
import Link from "next/link";
import LegalDocumentShell, {
  LegalPlainSummary,
  LegalPartBanner,
  LegalSection,
  type LegalTocGroup,
  type LegalCommitmentCard,
} from "@/components/LegalDocumentShell";

export const metadata: Metadata = {
  title: "Privacy Policy | SERP Hawk CRM",
  description:
    "Learn how SERP Hawk collects, uses, secures, and processes personal information and customer Service Data across SERP Hawk CRM workspaces.",
};

const commitments: LegalCommitmentCard[] = [
  {
    title: "Zero Ad-Based Revenue Model",
    description:
      "SERP Hawk is funded by software subscriptions—never advertisements. We never sell, rent, or trade your personal information or CRM records.",
  },
  {
    title: "You Own Your Service Data",
    description:
      "All leads, contacts, client profiles, proposals, calls, emails, and inventory inside your workspace belong strictly to your organization.",
  },
  {
    title: "Strict Workspace Isolation",
    description:
      "Every organization runs inside a tenant-isolated workspace protected by encryption in transit, signed host routing, and role-based access controls.",
  },
];

const tocGroups: LegalTocGroup[] = [
  {
    groupTitle: "Overview",
    items: [{ id: "commitment", label: "Privacy Commitment & Scope" }],
  },
  {
    groupTitle: "Part I — Data We Collect & Control",
    items: [
      { id: "info-we-collect", label: "1. Information SERP Hawk Collects" },
      { id: "purposes-of-use", label: "2. Purposes & Legal Bases for Processing" },
      { id: "data-sharing", label: "3. Who We Share Information With" },
      { id: "retention-part1", label: "4. Retention of Account Information" },
      { id: "your-choices", label: "5. Your Privacy Choices & Statutory Rights" },
    ],
  },
  {
    groupTitle: "Part II — Data Processed on Your Behalf",
    items: [
      { id: "service-data", label: "6. Service Data Entrusted to SERP Hawk" },
      { id: "ownership-processor", label: "7. Ownership & Processor Obligations" },
      { id: "admin-controls", label: "8. Workspace Admin Controls & Export" },
    ],
  },
  {
    groupTitle: "Part III — Integrations, AI & General",
    items: [
      { id: "google-api-disclosure", label: "9. Google API Services & Limited Use" },
      { id: "ai-capabilities", label: "10. AI-Assisted CRM Capabilities" },
      { id: "security-practices", label: "11. Data Security & Safeguards" },
      { id: "cookies-tracking", label: "12. Cookies & Session Storage" },
      { id: "international-children", label: "13. International Transfers & Minors" },
      { id: "policy-updates-contact", label: "14. Policy Updates & Contact Us" },
    ],
  },
];

export default function PrivacyPolicyPage() {
  return (
    <LegalDocumentShell
      activeDoc="privacy"
      eyebrow="Privacy Policy"
      title="Privacy Policy"
      subtitle="This Privacy Policy statement is made by SERP Hawk and applies to all websites, cloud CRM workspaces (including crm.serphawk.in and organization subdomains), public storefronts, and integrated services operated by SERP Hawk."
      effectiveDate="December 4, 2026"
      lastUpdated="December 4, 2026"
      commitments={commitments}
      tocGroups={tocGroups}
    >
      {/* Overview / Scope */}
      <LegalSection id="commitment" title="Privacy Commitment & Scope">
        <p>
          Privacy has been a foundational principle of SERP Hawk from day one. Unlike consumer
          platforms that monetize user attention, SERP Hawk provides cloud business software for
          sales teams, agencies, distributors, and educational institutions. Because our business
          model is straightforward software licensing, we have zero incentive—and a strict policy
          prohibition—against selling your data or serving behavioral advertisements inside our
          products.
        </p>
        <p>
          To keep our obligations transparent and easy to audit, this Privacy Policy is structured
          into <strong>three distinct parts</strong>:
        </p>
        <ul className="list-disc pl-6 space-y-1.5">
          <li>
            <strong>Part I – Information SERP Hawk Collects and Controls:</strong> Covers how we
            handle data about visitors to our websites, prospective customers, and registered
            workspace users where SERP Hawk acts as a <em>Data Controller</em> (or{" "}
            <em>Data Fiduciary</em>).
          </li>
          <li>
            <strong>Part II – Information SERP Hawk Processes on Your Behalf:</strong> Covers{" "}
            <em>Service Data</em> (such as CRM leads, client profiles, invoices, call transcripts,
            and inventory) that your organization stores and manages in SERP Hawk, where SERP Hawk
            acts strictly as a <em>Data Processor</em>.
          </li>
          <li>
            <strong>Part III – Integrations, AI &amp; General Provisions:</strong> Covers Google
            OAuth / Gmail API Limited Use compliance, AI-assisted CRM features, infrastructure
            security, international transfers, and how to reach our Privacy team.
          </li>
        </ul>
      </LegalSection>

      {/* PART I */}
      <LegalPartBanner
        partLabel="Part I"
        title="Information SERP Hawk Collects and Controls"
        description="Applies when SERP Hawk determines the purposes and means of processing account, billing, website, and support information."
      />

      <LegalSection id="info-we-collect" title="1. Information SERP Hawk Collects About You">
        <LegalPlainSummary>
          We collect only the account details you give us when signing up or contacting support,
          essential technical logs needed to secure your session, and basic profile details when
          you choose &ldquo;Continue with Google.&rdquo;
        </LegalPlainSummary>
        <p>We collect personal information only when we need it for a legitimate business purpose:</p>
        <ul className="list-disc pl-6 space-y-2">
          <li>
            <strong>Account &amp; Workspace Sign-Up Information:</strong> When you create a SERP
            Hawk workspace, request a demo, or are invited by an organization administrator, we
            collect your full name, business email address, company/organization name, phone number
            (optional or for verification), role, and hashed password credentials.
          </li>
          <li>
            <strong>Single Sign-On (Google OAuth) Information:</strong> If you sign in or sign up
            using Google Authentication, we receive your verified email address, display name, and
            Google account identifier (`openid`, `email`, `profile` scopes) to authenticate your
            session without storing a Google password.
          </li>
          <li>
            <strong>Billing &amp; Subscription Records:</strong> For paid subscriptions, we collect
            billing contact names, company billing addresses, GST/tax identifiers, plan selections,
            and transaction references. Full payment card numbers are processed directly by PCI-DSS
            compliant payment gateways and are not stored on SERP Hawk servers.
          </li>
          <li>
            <strong>Support, Feedback &amp; Enquiries:</strong> Information you submit through web
            forms, email correspondence, customization requests, or live product support channels.
          </li>
          <li>
            <strong>Technical &amp; Security Telemetry Collected Automatically:</strong> When you
            access SERP Hawk, our servers record standard operational metadata including IP
            address, browser user-agent, timezone/locale, workspace host context, visited page
            routes, API response timings, and authentication audit events to prevent abuse and
            troubleshoot errors.
          </li>
        </ul>
      </LegalSection>

      <LegalSection id="purposes-of-use" title="2. Purposes & Legal Bases for Using Information">
        <p>We use the information collected under Part I for the following purposes:</p>
        <ul className="list-disc pl-6 space-y-2">
          <li>
            <strong>Provisioning &amp; Operating Your Account:</strong> Creating your workspace
            (including dedicated `<span className="font-mono text-xs">yourcompany.serphawk.in</span>`
            subdomains), authenticating logins, sending one-time verification codes (OTPs), and
            enforcing role-based permissions.
          </li>
          <li>
            <strong>Transactional &amp; Service Communications:</strong> Sending password resets,
            workspace invitations, billing receipts, security alerts, and critical service notices.
          </li>
          <li>
            <strong>Security, Fraud Prevention &amp; Abuse Detection:</strong> Detecting
            unauthorized sign-in attempts, enforcing rate limits, verifying signed company domain
            proxies, and maintaining audit logs.
          </li>
          <li>
            <strong>Product Reliability &amp; Support:</strong> Diagnosing technical issues,
            monitoring API performance, and responding to customer support tickets.
          </li>
          <li>
            <strong>Legal &amp; Tax Compliance:</strong> Fulfilling statutory accounting, tax
            invoicing, and regulatory obligations.
          </li>
        </ul>
        <p>
          <strong>Legal Bases (EEA/UK GDPR &amp; India DPDP Act):</strong> Depending on your
          jurisdiction, our processing relies on: (a) performance of our contract with you (see our{" "}
          <Link href="/terms" className="text-indigo-600 font-medium underline underline-offset-2">
            Terms of Service
          </Link>
          ), (b) our legitimate interests in securing and improving SERP Hawk Services, (c) your
          affirmative consent where requested (which you may withdraw at any time), and (d)
          compliance with legal obligations.
        </p>
      </LegalSection>

      <LegalSection id="data-sharing" title="3. Who We Share Information With">
        <LegalPlainSummary>
          We never sell personal data to third parties or data brokers. Access is restricted to
          authorized SERP Hawk personnel and vetted infrastructure sub-processors under strict
          confidentiality and data protection agreements.
        </LegalPlainSummary>
        <p>
          We do not sell, rent, or trade any personal information. We share Part I information only
          in the limited circumstances below:
        </p>
        <ul className="list-disc pl-6 space-y-2">
          <li>
            <strong>Authorized Employees &amp; Contractors:</strong> Restricted on a strict
            need-to-know basis, bound by confidentiality obligations and access logging.
          </li>
          <li>
            <strong>Infrastructure &amp; Cloud Sub-Processors:</strong> Trusted cloud hosting,
            managed PostgreSQL database providers, transactional email delivery services, cloud
            object storage, and telephony/AI infrastructure providers strictly as necessary to
            deliver SERP Hawk Services under written data processing obligations.
          </li>
          <li>
            <strong>Your Workspace Administrator:</strong> If your account belongs to an
            organization&apos;s workspace (for example, using your corporate domain or an admin
            invitation), your workspace administrator can view and manage your user profile, role,
            and activity within that workspace.
          </li>
          <li>
            <strong>Legal Requirements &amp; Business Transfers:</strong> Where required by valid
            court order, subpoena, or applicable law, or in connection with a merger, acquisition,
            or reorganization subject to equivalent privacy protections.
          </li>
        </ul>
      </LegalSection>

      <LegalSection id="retention-part1" title="4. Retention of Account Information">
        <p>
          We retain your account information for as long as your SERP Hawk account or organization
          workspace remains active. When an account or self-service trial workspace is terminated,
          we delete or anonymize personal account data within commercially reasonable timelines
          (typically within 30 to 90 days), except where longer retention is required for tax,
          accounting, fraud-prevention, dispute-resolution, or statutory compliance purposes.
        </p>
      </LegalSection>

      <LegalSection id="your-choices" title="5. Your Privacy Choices & Statutory Rights">
        <p>
          Subject to applicable data protection laws—including India&apos;s Digital Personal Data
          Protection Act (DPDP Act, 2023), the EU/UK General Data Protection Regulation (GDPR), and
          the California Consumer Privacy Act (CCPA/CPRA)—you have the right to:
        </p>
        <ul className="list-disc pl-6 space-y-1.5">
          <li>
            <strong>Access &amp; Portability:</strong> Request a copy of the personal data we hold
            about you in a structured, machine-readable format.
          </li>
          <li>
            <strong>Correction / Rectification:</strong> Update inaccurate or incomplete profile
            information directly from your account settings or by contacting us.
          </li>
          <li>
            <strong>Erasure (&ldquo;Right to be Forgotten&rdquo;):</strong> Request deletion of
            your personal account data when no longer required for active services or legal
            compliance.
          </li>
          <li>
            <strong>Restriction, Objection &amp; Consent Withdrawal:</strong> Object to non-essential
            processing, opt out of promotional communications at any time, or revoke connected
            third-party OAuth integrations.
          </li>
          <li>
            <strong>Grievance Redressal:</strong> Lodge a complaint with our Privacy Officer at{" "}
            <a
              href="mailto:privacy@serphawk.in"
              className="text-indigo-600 font-medium underline underline-offset-2"
            >
              privacy@serphawk.in
            </a>{" "}
            or with your local supervisory/data protection authority.
          </li>
        </ul>
      </LegalSection>

      {/* PART II */}
      <LegalPartBanner
        partLabel="Part II"
        title="Information SERP Hawk Processes on Your Behalf (Service Data)"
        description="Applies to CRM records, communications, documents, and storefront orders that your organization stores inside SERP Hawk."
      />

      <LegalSection id="service-data" title="6. Service Data Entrusted to SERP Hawk">
        <LegalPlainSummary>
          &ldquo;Service Data&rdquo; means all business records you put into SERP Hawk—your leads,
          clients, student admissions, inventory, invoices, call recordings, meeting notes, and
          connected emails. We process it solely to run the features your organization enables.
        </LegalPlainSummary>
        <p>
          When your organization uses SERP Hawk modules, you and your team (or your prospective
          customers via public lead forms and online storefronts) submit data into your workspace
          (&ldquo;<strong>Service Data</strong>&rdquo;). Depending on the modules enabled for your
          tenant, Service Data may include:
        </p>
        <ul className="list-disc pl-6 space-y-2">
          <li>
            <strong>CRM &amp; Admissions Records:</strong> Lead enquiries, contact details, client
            company profiles, follow-ups, tasks, project milestones, and B2C student/course/batch
            enrollment records.
          </li>
          <li>
            <strong>Proposals, Billing &amp; Public Storefront Orders:</strong> Commercial
            proposals, invoices, fee receipts, product catalogs, stock movements, and customer
            checkout details submitted via public storefront or proposal links.
          </li>
          <li>
            <strong>Communications &amp; Meeting Records:</strong> Outreach emails, connected inbox
            threads, telephony call logs, optional AI voice call recordings/transcripts, and
            meeting minutes/action items generated via the Meeting Facilitator module.
          </li>
          <li>
            <strong>Uploaded Files &amp; Imports:</strong> Spreadsheets (CSV/XLSX), PDFs, logos,
            product images, and client documents uploaded to your workspace.
          </li>
        </ul>
      </LegalSection>

      <LegalSection id="ownership-processor" title="7. Customer Ownership & Processor Obligations">
        <p>
          <strong>You Own Your Service Data:</strong> Your organization retains full ownership and
          control over all Service Data stored in your workspace. Under data protection laws, your
          organization acts as the <em>Data Controller</em> (or <em>Data Fiduciary</em>) and SERP
          Hawk acts strictly as the <em>Data Processor</em>.
        </p>
        <ul className="list-disc pl-6 space-y-2">
          <li>
            <strong>Processing Only on Instructions:</strong> SERP Hawk processes Service Data
            solely in accordance with your workspace configuration and instructions to provide,
            secure, and support the subscribed Services.
          </li>
          <li>
            <strong>Multi-Tenant Logical Isolation:</strong> Database queries, API endpoints, file
            paths, and domain routing enforce tenant-level isolation (`tenant_id` scoping and
            optional PostgreSQL Row-Level Security) so one organization&apos;s workspace records
            are never accessible to another customer&apos;s workspace.
          </li>
          <li>
            <strong>End-Customer Privacy Requests:</strong> If an individual (such as one of your
            leads, clients, or students) contacts SERP Hawk directly requesting access to or
            deletion of their record inside your CRM workspace, we will refer the request to your
            organization administrator unless legally prohibited from doing so.
          </li>
        </ul>
      </LegalSection>

      <LegalSection id="admin-controls" title="8. Workspace Administrator Controls, Export & Deletion">
        <p>
          Workspace administrators control user roles, module entitlements, public storefront
          visibility, connected integrations, and record retention within their workspace. You may
          export your CRM records at any time while your subscription is active. When an
          organization workspace is permanently deleted, SERP Hawk purges associated Service Data
          from active databases in accordance with our standard deletion lifecycle.
        </p>
      </LegalSection>

      {/* PART III */}
      <LegalPartBanner
        partLabel="Part III"
        title="Google API Disclosure, AI Capabilities & General Provisions"
        description="Specific disclosures governing Google Workspace integrations, AI productivity tools, security architecture, and contact channels."
      />

      <LegalSection id="google-api-disclosure" title="9. Google API Services & Limited Use Disclosure">
        <LegalPlainSummary>
          SERP Hawk&apos;s use of Google Sign-In and optional Gmail Inbox sync strictly complies
          with the Google API Services User Data Policy, including Limited Use requirements. We
          never use Gmail data for ads or to train generalized AI models.
        </LegalPlainSummary>
        <p>
          SERP Hawk&apos;s use and transfer to any other app of information received from Google
          APIs will adhere to the{" "}
          <a
            href="https://developers.google.com/terms/api-services-user-data-policy"
            target="_blank"
            rel="noopener noreferrer"
            className="text-indigo-600 font-semibold underline underline-offset-2"
          >
            Google API Services User Data Policy
          </a>
          , including the <strong>Limited Use</strong> requirements. Specifically:
        </p>
        <ul className="list-disc pl-6 space-y-2">
          <li>
            <strong>Google Sign-In (`openid`, `email`, `profile`):</strong> Used solely to verify
            your identity, create or match your SERP Hawk user account, and sign you into your
            authorized workspace.
          </li>
          <li>
            <strong>Optional Gmail Inbox Sync (`gmail.readonly`):</strong> Only when an authorized
            user explicitly connects their Gmail account under{" "}
            <em>Settings &rarr; Email Tracker</em>, SERP Hawk accesses recent message metadata and
            content strictly to surface relevant business enquiries and lead correspondence inside
            that user&apos;s CRM workspace for review and verification.
          </li>
          <li>
            <strong>Strict Limited Use Guarantees:</strong> Google user data is (i) never sold to
            third parties, (ii) never used for serving or targeting advertisements, (iii) never
            used to build creditworthiness or lending profiles, (iv) never used to train
            generalized or foundation third-party AI/ML models, and (v) never read by humans unless
            you give explicit affirmative consent for a specific support investigation, or where
            strictly necessary for security abuse investigation or legal compliance.
          </li>
          <li>
            <strong>Revoking Access Anytime:</strong> You can disconnect your Google integration at
            any time inside SERP Hawk Settings or directly from your{" "}
            <a
              href="https://myaccount.google.com/permissions"
              target="_blank"
              rel="noopener noreferrer"
              className="text-indigo-600 font-medium underline underline-offset-2"
            >
              Google Account Third-Party Connections
            </a>{" "}
            page.
          </li>
        </ul>
      </LegalSection>

      <LegalSection id="ai-capabilities" title="10. AI-Assisted CRM Capabilities">
        <p>
          SERP Hawk includes optional AI-assisted modules—such as Email Agent research and
          outreach drafting, AI Voice Calling / pitch generation, AI Reports, and AI Meeting
          Facilitator transcription and minutes. When your workspace invokes an AI feature:
        </p>
        <ul className="list-disc pl-6 space-y-1.5">
          <li>
            Only the context required to fulfill that specific action (for example, a lead&apos;s
            public website, call transcript, or meeting audio) is transmitted over encrypted API
            channels to our configured enterprise LLM / speech providers.
          </li>
          <li>
            We do not permit your workspace&apos;s private Service Data to be shared across other
            SERP Hawk tenants, nor do we sell or publish AI prompts or outputs.
          </li>
          <li>
            Workspace administrators can enable or disable individual AI modules (such as automatic
            lead calling or meeting bots) per workspace.
          </li>
        </ul>
      </LegalSection>

      <LegalSection id="security-practices" title="11. Data Security & Infrastructure Safeguards">
        <p>
          We implement administrative, technical, and organizational safeguards designed to protect
          Personal Information and Service Data against unauthorized access, alteration, or loss:
        </p>
        <ul className="list-disc pl-6 space-y-1.5">
          <li>
            <strong>Encryption in Transit &amp; Secret Protection:</strong> All browser and API
            traffic is encrypted via HTTPS/TLS 1.2+. Passwords are stored using salted
            cryptographic hashes, and session/handoff tokens are cryptographically signed with
            HMAC-SHA256.
          </li>
          <li>
            <strong>Verified Multi-Tenant Host Routing:</strong> Subdomain workspace requests are
            authenticated via timestamped HMAC proxy signatures to prevent cross-tenant spoofing.
          </li>
          <li>
            <strong>Granular Role-Based Access Control (RBAC):</strong> Workspace admins control
            access across roles (Admin, SalesManager, Sales/Employee, Admissions, Instructor,
            Student, Supplier, Client, ProjectMember) and module gates.
          </li>
        </ul>
      </LegalSection>

      <LegalSection id="cookies-tracking" title="12. Cookies & Browser Storage">
        <p>
          SERP Hawk uses strictly necessary browser storage (`localStorage`, `sessionStorage`, and
          essential HTTP headers/cookies) to maintain your authenticated session token, active
          workspace context, UI theme (light/dark), and language preferences. We do not embed
          third-party cross-site advertising trackers inside the SERP Hawk CRM application.
        </p>
      </LegalSection>

      <LegalSection id="international-children" title="13. International Data Transfers & Children's Privacy">
        <p>
          <strong>Cross-Border Processing:</strong> SERP Hawk&apos;s cloud infrastructure and vetted
          sub-processors may process and store data in India, the United States, Singapore, or the
          European Union. Where personal data is transferred across borders, we rely on recognized
          contractual safeguards (such as Standard Contractual Clauses or equivalent statutory
          mechanisms) to ensure an adequate level of protection.
        </p>
        <p>
          <strong>Children&apos;s Privacy:</strong> SERP Hawk websites and B2B SaaS workspaces are
          not directed to children under the age of 16 (or 18 where required by local law), and we
          do not knowingly collect personal account sign-ups from minors. Where educational
          institutions use the SERP Hawk Institute module to manage student enrollments, the
          institution is responsible for obtaining any required parental or guardian consent.
        </p>
      </LegalSection>

      <LegalSection id="policy-updates-contact" title="14. Changes to This Policy & Contact Information">
        <p>
          We may update this Privacy Policy periodically to reflect new product capabilities,
          security enhancements, or regulatory changes. When we make material updates, we will
          revise the &ldquo;Last Updated&rdquo; date at the top of this page and, where appropriate,
          notify workspace administrators via email or an in-app notice.
        </p>
        <div className="mt-4 rounded-xl border border-slate-200 bg-slate-50 p-5 text-sm space-y-1.5">
          <p className="font-bold text-slate-900">SERP Hawk — Privacy &amp; Data Protection Team</p>
          <p>
            <strong>Privacy &amp; Data Rights Enquiries:</strong>{" "}
            <a
              href="mailto:privacy@serphawk.in"
              className="text-indigo-600 font-semibold underline underline-offset-2"
            >
              privacy@serphawk.in
            </a>
          </p>
          <p>
            <strong>General Support:</strong>{" "}
            <a
              href="mailto:support@serphawk.in"
              className="text-indigo-600 font-semibold underline underline-offset-2"
            >
              support@serphawk.in
            </a>
          </p>
          <p>
            <strong>Website:</strong>{" "}
            <a
              href="https://serphawk.in"
              className="text-indigo-600 font-semibold underline underline-offset-2"
            >
              https://serphawk.in
            </a>
          </p>
        </div>
      </LegalSection>
    </LegalDocumentShell>
  );
}
