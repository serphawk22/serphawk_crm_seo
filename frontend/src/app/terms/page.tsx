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
  title: "Terms of Service | SERP Hawk CRM",
  description:
    "Read the SERP Hawk General Terms of Service governing cloud CRM workspaces, subscriptions, acceptable use, customer data ownership, and third-party integrations.",
};

const commitments: LegalCommitmentCard[] = [
  {
    title: "Transparent Master Agreement",
    description:
      "Clear rules governing self-service trials, paid organization workspaces, multi-user roles, and subscription renewals with no hidden lock-in.",
  },
  {
    title: "100% Customer Data Ownership",
    description:
      "Your organization retains full ownership and intellectual property rights over all leads, client records, proposals, catalogs, and files.",
  },
  {
    title: "Enterprise-Grade Governance",
    description:
      "Dedicated subdomain routing, granular administrator controls, responsible AI & telephony guardrails, and clear data export protections.",
  },
];

const tocGroups: LegalTocGroup[] = [
  {
    groupTitle: "Core Agreement",
    items: [
      { id: "preamble", label: "Preamble & Acceptance of Terms" },
      { id: "service-description", label: "1. Description of Service" },
      { id: "trials-beta", label: "2. Demo Workspaces, Free Trials & Beta" },
    ],
  },
  {
    groupTitle: "Accounts, Workspaces & Billing",
    items: [
      { id: "signup-security", label: "3. Sign-Up Obligations & Account Security" },
      { id: "org-admins", label: "4. Organization Accounts & Administrators" },
      { id: "fees-payments", label: "5. Subscription Fees, Billing & Taxes" },
      { id: "acceptable-use", label: "6. Restrictions & Acceptable Use" },
    ],
  },
  {
    groupTitle: "Data, Storefront & Integrations",
    items: [
      { id: "customer-data", label: "7. Customer Data Ownership & Public Links" },
      { id: "third-party-ai", label: "8. Third-Party Integrations, Telephony & AI" },
      { id: "intellectual-property", label: "9. Intellectual Property Rights" },
      { id: "privacy-confidentiality", label: "10. Data Protection & Confidentiality" },
    ],
  },
  {
    groupTitle: "Liability, Termination & Law",
    items: [
      { id: "warranties", label: "11. Disclaimer of Warranties" },
      { id: "limitation-liability", label: "12. Limitation of Liability" },
      { id: "indemnification", label: "13. Indemnification" },
      { id: "suspension-termination", label: "14. Suspension, Termination & Data Export" },
      { id: "governing-law", label: "15. Governing Law, Disputes & Contact" },
    ],
  },
];

export default function TermsOfServicePage() {
  return (
    <LegalDocumentShell
      activeDoc="terms"
      eyebrow="General Terms of Service"
      title="General Terms of Service"
      subtitle="This Master Subscription and General Terms of Service Agreement governs your access to and use of SERP Hawk's cloud CRM suite, organization workspaces, public storefronts, APIs, and AI-assisted business tools."
      effectiveDate="December 4, 2026"
      lastUpdated="December 4, 2026"
      commitments={commitments}
      tocGroups={tocGroups}
    >
      {/* Preamble */}
      <LegalSection id="preamble" title="Preamble & Acceptance of the Agreement">
        <p>
          This Agreement is between <strong>SERP Hawk</strong> (&ldquo;SERP Hawk,&rdquo;
          &ldquo;we,&rdquo; &ldquo;us,&rdquo; or &ldquo;our&rdquo;) and the individual or legal
          entity agreeing to these terms (&ldquo;Customer,&rdquo; &ldquo;Organization,&rdquo;
          &ldquo;you,&rdquo; or &ldquo;your&rdquo;). If you are registering for or accessing a SERP
          Hawk workspace on behalf of a company, agency, educational institution, or other legal
          entity, you represent and warrant that you have the authority to bind that entity to
          these General Terms of Service.
        </p>
        <p>
          By clicking &ldquo;Sign Up,&rdquo; &ldquo;Continue with Google,&rdquo; executing an Order
          Form, or otherwise accessing or using any SERP Hawk Service, you acknowledge that you
          have read, understood, and agreed to be bound by this Agreement and our{" "}
          <Link href="/privacy" className="text-indigo-600 font-medium underline underline-offset-2">
            Privacy Policy
          </Link>
          . You must be of legal age to enter into a binding contract (at least 18 years old) to
          register a workspace. If you do not agree with these Terms, do not access or use the
          Services.
        </p>
      </LegalSection>

      <LegalPartBanner
        partLabel="Section Group A"
        title="The SERP Hawk Cloud Suite & Trial Access"
        description="Scope of cloud services, modular workspace entitlements, self-service evaluation accounts, and preview capabilities."
      />

      <LegalSection id="service-description" title="1. Description of Service">
        <p>
          SERP Hawk provides a multi-tenant cloud software suite for managing customer
          relationships, sales pipelines, B2C student admissions, client deliverables, commercial
          proposals, billing and invoicing, inventory and supplier workflows, public online
          storefronts, and AI-assisted outreach, calling, and meeting productivity (collectively,
          the &ldquo;<strong>Services</strong>&rdquo;).
        </p>
        <p>
          Available modules and usage limits depend on your workspace plan and configuration. You
          may access the Services via supported modern web browsers using an internet connection
          that you procure and maintain at your own expense.
        </p>
      </LegalSection>

      <LegalSection id="trials-beta" title="2. Demo Workspaces, Free Trials & Beta Services">
        <LegalPlainSummary>
          Self-service demo workspaces let you evaluate SERP Hawk within clearly displayed usage
          caps before upgrading to a paid organization plan. Beta or preview features are optional
          and provided for evaluation.
        </LegalPlainSummary>
        <ul className="list-disc pl-6 space-y-2">
          <li>
            <strong>Self-Service Demo &amp; Trial Workspaces:</strong> If you register for a free
            trial or self-service demo workspace, SERP Hawk makes applicable modules available to
            you subject to trial record, email, search, and call limits until the earlier of (a)
            upgrade to a paid subscription, (b) termination by you, or (c) expiration or
            deactivation of the trial at SERP Hawk&apos;s discretion.
          </li>
          <li>
            <strong>Beta / Early-Access Features:</strong> Occasionally we may offer preview,
            experimental, or AI-beta capabilities designated as &ldquo;Beta,&rdquo;
            &ldquo;Preview,&rdquo; or &ldquo;Labs.&rdquo; Beta Services are optional, may be
            modified or discontinued at any time, and are provided without SLA commitments.
          </li>
        </ul>
      </LegalSection>

      <LegalPartBanner
        partLabel="Section Group B"
        title="Accounts, Organization Governance, Billing & Acceptable Use"
        description="Your responsibilities regarding credentials, workspace administrators, fees, and lawful business conduct."
      />

      <LegalSection id="signup-security" title="3. User Sign-Up Obligations & Account Security">
        <p>To access the Services, you must have a valid user account. You agree to:</p>
        <ul className="list-disc pl-6 space-y-1.5">
          <li>
            Provide true, accurate, current, and complete registration information (including a
            valid, verifiable email address and accurate organization details) and keep it updated.
          </li>
          <li>
            Maintain the confidentiality of your passwords, API keys, webhook tokens, and Single
            Sign-On credentials, and remain responsible for all activities conducted under your
            authenticated accounts.
          </li>
          <li>
            Notify SERP Hawk immediately at{" "}
            <a
              href="mailto:support@serphawk.in"
              className="text-indigo-600 font-medium underline underline-offset-2"
            >
              support@serphawk.in
            </a>{" "}
            if you suspect any unauthorized access to your account or workspace subdomain.
          </li>
        </ul>
      </LegalSection>

      <LegalSection id="org-admins" title="4. Organization Accounts, Subdomains & Administrators">
        <p>
          When an organization provisions a SERP Hawk workspace (including a dedicated company
          subdomain such as `<span className="font-mono text-xs">company.serphawk.in</span>`), one
          or more users are designated as Workspace Administrators:
        </p>
        <ul className="list-disc pl-6 space-y-2">
          <li>
            <strong>Administrator Authority:</strong> Workspace Administrators may invite, assign
            roles to, suspend, or deactivate users within that workspace; configure module
            entitlements; manage public lead forms and online storefronts; and access, export, or
            delete workspace records.
          </li>
          <li>
            <strong>Subdomain Names:</strong> SERP Hawk reserves the right to reclaim or refuse
            workspace slugs that impersonate another brand, infringe third-party trademarks, or use
            reserved system identifiers.
          </li>
          <li>
            <strong>Internal Disputes:</strong> You are solely responsible for internal governance
            policies and resolving any disputes among users or administrators within your
            organization.
          </li>
        </ul>
      </LegalSection>

      <LegalSection id="fees-payments" title="5. Subscription Fees, Billing & Taxes">
        <ul className="list-disc pl-6 space-y-2">
          <li>
            <strong>Subscription Plans &amp; Renewals:</strong> Paid subscriptions are billed in
            advance on a monthly, annual, or custom Order Form cycle as agreed at purchase. Unless
            cancelled prior to the end of the current billing period, subscriptions renew
            automatically for successive periods of equal duration.
          </li>
          <li>
            <strong>Upgrades &amp; Usage Add-Ons:</strong> Upgrading plan tiers, adding seats, or
            purchasing telephony/AI usage credits takes effect immediately upon confirmation and
            will be prorated or billed as specified on your invoice.
          </li>
          <li>
            <strong>Taxes:</strong> Listed fees are exclusive of applicable Goods and Services Tax
            (GST), VAT, withholding taxes, or similar governmental levies, which Customer is
            responsible for paying in addition to subscription fees.
          </li>
          <li>
            <strong>Non-Payment:</strong> Overdue balances remaining unpaid after reasonable notice
            may result in temporary workspace read-only restriction or suspension until settled.
          </li>
        </ul>
      </LegalSection>

      <LegalSection id="acceptable-use" title="6. Restrictions on Use & Communications Compliance">
        <LegalPlainSummary>
          Use SERP Hawk responsibly for legitimate business operations. Do not send unsolicited
          spam, violate Do-Not-Disturb / telemarketing laws when using Email or AI Calling tools,
          or attempt to probe or reverse-engineer our infrastructure.
        </LegalPlainSummary>
        <p>In addition to all other terms of this Agreement, you shall not (and shall not permit any user or third party to):</p>
        <ul className="list-disc pl-6 space-y-2">
          <li>
            License, sublicense, sell, resell, rent, or commercially exploit the Services on a
            service-bureau basis without SERP Hawk&apos;s prior written authorization;
          </li>
          <li>
            Reverse-engineer, decompile, disassemble, or attempt to extract the source code,
            proprietary prompts, or underlying architecture of the Services;
          </li>
          <li>
            Attempt unauthorized access to another tenant&apos;s workspace, bypass rate limits or
            usage quotas, run unapproved vulnerability scans, or transmit malware, trojans, or
            harmful payloads;
          </li>
          <li>
            <strong>Anti-Spam &amp; Automated Calling Compliance:</strong> Use SERP Hawk Email
            Campaigns, Email Agent, WhatsApp sharing, or AI Voice Calling to send unsolicited bulk
            spam, phishing content, or unlawful robocalls, or contact individuals in violation of
            TRAI DND regulations, TCPA, CAN-SPAM, GDPR ePrivacy rules, or equivalent local
            telecommunications and consent laws;
          </li>
          <li>
            Publish unlawful, counterfeit, deceptive, or prohibited goods or content through SERP
            Hawk Public Online Storefronts, Proposals, or Blogs.
          </li>
        </ul>
      </LegalSection>

      <LegalPartBanner
        partLabel="Section Group C"
        title="Data Ownership, Third-Party Integrations & Intellectual Property"
        description="How your data, published storefront catalogs, connected APIs, and platform IP are governed."
      />

      <LegalSection id="customer-data" title="7. Customer Data Ownership & Public Storefront Content">
        <p>
          <strong>You Own Your Data:</strong> As between SERP Hawk and Customer, you retain all
          right, title, and interest (including all intellectual property rights) in and to the
          electronic data, CRM records, documents, catalogs, and communications submitted to your
          workspace (&ldquo;<strong>Customer Data</strong>&rdquo;).
        </p>
        <p>
          <strong>Limited License to Provide the Services:</strong> You grant SERP Hawk a limited,
          worldwide, non-exclusive, royalty-free license to host, store, transmit, index, back up,
          and display Customer Data strictly as necessary to provide, secure, and maintain the
          Services according to your workspace settings.
        </p>
        <p>
          <strong>Publicly Shared Links &amp; Online Storefront:</strong> When you explicitly enable
          a public link—such as publishing inventory items to your Public Online Storefront
          (`/storefront`), sharing a client proposal link, publishing a blog post, or deploying a
          public lead intake form—you instruct SERP Hawk to make that selected content publicly
          viewable to anyone with the link until you unpublish or disable it. You remain solely
          responsible for the accuracy of your product pricing, stock availability, tax compliance,
          and order fulfillment with your buyers.
        </p>
      </LegalSection>

      <LegalSection id="third-party-ai" title="8. Third-Party Applications, Telephony & AI Features">
        <ul className="list-disc pl-6 space-y-2">
          <li>
            <strong>Connected Services:</strong> The Services enable optional integrations with
            third-party platforms—such as Google Sign-In, Google Workspace / Gmail API, Twilio
            voice telephony, cloud storage, WhatsApp deep links, and AI model providers. Your use
            of third-party services remains subject to the respective provider&apos;s terms and
            policies.
          </li>
          <li>
            <strong>AI Output Review Responsibility:</strong> AI-generated summaries, outreach
            drafts, call pitches, lead research insights, and meeting minutes are probabilistic
            decision-support tools. You are responsible for reviewing AI-generated outputs for
            accuracy and suitability before relying on them for commercial, financial, or legal
            decisions.
          </li>
        </ul>
      </LegalSection>

      <LegalSection id="intellectual-property" title="9. Intellectual Property Rights">
        <p>
          SERP Hawk and its licensors own and retain all right, title, and interest in and to the
          SERP Hawk platform, software code, user interface designs, multi-tenant architecture,
          documentation, logos, and trademarks. No rights or licenses are granted to you except as
          expressly set forth in this Agreement. Any voluntary product suggestions or feature
          feedback you provide may be incorporated into the Services without obligation or royalty.
        </p>
      </LegalSection>

      <LegalSection id="privacy-confidentiality" title="10. Data Protection & Confidentiality">
        <p>
          Our collection, security, and processing of personal data and Customer Data are governed
          by the{" "}
          <Link href="/privacy" className="text-indigo-600 font-semibold underline underline-offset-2">
            SERP Hawk Privacy Policy
          </Link>
          , which is incorporated into this Agreement by reference. Each party agrees to protect
          the other party&apos;s non-public Confidential Information using at least the same degree
          of care it uses to protect its own confidential information of similar sensitivity (and
          no less than reasonable care), and not to disclose it except to authorized personnel and
          sub-processors bound by equivalent confidentiality obligations.
        </p>
      </LegalSection>

      <LegalPartBanner
        partLabel="Section Group D"
        title="Warranties, Liability, Termination & Governing Law"
        description="Legal allocations of risk, account lifecycle rules, and dispute resolution."
      />

      <LegalSection id="warranties" title="11. Disclaimer of Warranties">
        <p>
          EXCEPT AS EXPRESSLY STATED IN AN EXECUTED ENTERPRISE AGREEMENT, YOU EXPRESSLY UNDERSTAND
          AND AGREE THAT THE SERVICES ARE PROVIDED ON AN &ldquo;AS IS&rdquo; AND &ldquo;AS
          AVAILABLE&rdquo; BASIS. SERP HAWK EXPRESSLY DISCLAIMS ALL WARRANTIES OF ANY KIND, WHETHER
          EXPRESS, IMPLIED, OR STATUTORY, INCLUDING BUT NOT LIMITED TO IMPLIED WARRANTIES OF
          MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE, AND NON-INFRINGEMENT. WHILE WE STRIVE
          FOR HIGH AVAILABILITY AND DATA INTEGRITY, SERP HAWK DOES NOT WARRANT THAT THE SERVICES
          WILL BE UNINTERRUPTED, COMPLETELY ERROR-FREE, OR IMMUNE FROM THIRD-PARTY TELEPHONY OR
          NETWORK OUTAGES.
        </p>
      </LegalSection>

      <LegalSection id="limitation-liability" title="12. Limitation of Liability">
        <p>
          TO THE MAXIMUM EXTENT PERMITTED BY APPLICABLE LAW, IN NO EVENT SHALL SERP HAWK OR ITS
          AFFILIATES, OFFICERS, OR SUPPLIERS BE LIABLE FOR ANY INDIRECT, INCIDENTAL, SPECIAL,
          CONSEQUENTIAL, EXEMPLARY, OR PUNITIVE DAMAGES, OR ANY LOSS OF PROFITS, REVENUE, GOODWILL,
          OR BUSINESS INTERRUPTION ARISING OUT OF OR RELATED TO THIS AGREEMENT OR THE USE OR
          INABILITY TO USE THE SERVICES, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGES.
        </p>
        <p>
          SERP HAWK&apos;S ENTIRE AGGREGATE LIABILITY UNDER OR IN CONNECTION WITH THIS AGREEMENT
          SHALL IN NO EVENT EXCEED THE GREATER OF: (A) THE TOTAL SUBSCRIPTION FEES ACTUALLY PAID BY
          YOU TO SERP HAWK FOR THE APPLICABLE WORKSPACE DURING THE TWELVE (12) MONTHS IMMEDIATELY
          PRECEDING THE EVENT GIVING RISE TO THE CLAIM, OR (B) ONE HUNDRED U.S. DOLLARS (USD $100)
          OR ITS INR EQUIVALENT FOR FREE/TRIAL USERS.
        </p>
      </LegalSection>

      <LegalSection id="indemnification" title="13. Indemnification">
        <p>
          You agree to indemnify, defend, and hold harmless SERP Hawk, its affiliates, officers,
          and employees from and against any third-party claims, regulatory penalties, damages, and
          reasonable legal expenses arising from: (a) your Customer Data or Public Storefront
          offerings, (b) your violation of Section 6 (Acceptable Use &amp; Communications
          Compliance), or (c) your infringement of any third-party intellectual property, privacy,
          or consumer protection rights.
        </p>
      </LegalSection>

      <LegalSection id="suspension-termination" title="14. Suspension, Termination & Data Retrieval">
        <ul className="list-disc pl-6 space-y-2">
          <li>
            <strong>Termination by You:</strong> You may cancel your subscription or close your
            workspace at any time through your account administrator settings or by contacting{" "}
            <a
              href="mailto:support@serphawk.in"
              className="text-indigo-600 font-medium underline underline-offset-2"
            >
              support@serphawk.in
            </a>
            .
          </li>
          <li>
            <strong>Suspension or Termination for Cause:</strong> SERP Hawk may suspend or
            terminate access to a user account or workspace if we reasonably determine that (i) you
            have materially breached this Agreement (including spam, unlawful calling, or security
            abuse), (ii) fees remain overdue after notice, or (iii) suspension is necessary to
            prevent imminent harm to the platform or other customers.
          </li>
          <li>
            <strong>Data Export &amp; Post-Termination Deletion:</strong> Upon request made within
            thirty (30) days following subscription expiration or termination (other than
            termination for unlawful/abusive conduct), SERP Hawk will provide reasonable access to
            export your core Customer Data, after which workspace records will be permanently
            deleted in accordance with our{" "}
            <Link href="/privacy" className="text-indigo-600 font-medium underline underline-offset-2">
              Privacy Policy
            </Link>
            .
          </li>
        </ul>
      </LegalSection>

      <LegalSection id="governing-law" title="15. Governing Law, Modifications & Contact">
        <p>
          <strong>Governing Law &amp; Jurisdiction:</strong> This Agreement shall be governed by
          and construed in accordance with the laws of India, without regard to conflict-of-law
          principles. Any dispute, controversy, or claim arising out of or relating to this
          Agreement that cannot be resolved amicably within thirty (30) days of written notice
          shall be subject to the exclusive jurisdiction of the competent courts in India.
        </p>
        <p>
          <strong>Modifications to Terms:</strong> We may modify these General Terms of Service
          from time to time by posting the updated terms at{" "}
          <Link href="/terms" className="text-indigo-600 font-medium underline underline-offset-2">
            https://crm.serphawk.in/terms
          </Link>{" "}
          with an updated effective date. For material changes affecting paid subscriptions, we
          will provide advance notice via email or an in-application banner. Continued use of the
          Services after the effective date constitutes acceptance of the updated Terms.
        </p>
        <div className="mt-4 rounded-xl border border-slate-200 bg-slate-50 p-5 text-sm space-y-1.5">
          <p className="font-bold text-slate-900">SERP Hawk — Legal &amp; Compliance</p>
          <p>
            <strong>Legal &amp; Contractual Notices:</strong>{" "}
            <a
              href="mailto:support@serphawk.in"
              className="text-indigo-600 font-semibold underline underline-offset-2"
            >
              support@serphawk.in
            </a>{" "}
            /{" "}
            <a
              href="mailto:privacy@serphawk.in"
              className="text-indigo-600 font-semibold underline underline-offset-2"
            >
              privacy@serphawk.in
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
