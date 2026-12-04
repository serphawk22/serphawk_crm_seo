"use client";

import React, { useEffect, useState } from "react";
import Image from "next/image";
import Link from "next/link";
import {
  ShieldCheck,
  FileText,
  Printer,
  ChevronRight,
  ChevronDown,
  Lock,
  CheckCircle2,
  Mail,
  ArrowUpRight,
} from "lucide-react";

export interface LegalTocGroup {
  groupTitle: string;
  items: { id: string; label: string }[];
}

export interface LegalCommitmentCard {
  title: string;
  description: string;
}

interface LegalDocumentShellProps {
  activeDoc: "privacy" | "terms";
  eyebrow: string;
  title: string;
  subtitle: string;
  effectiveDate: string;
  lastUpdated: string;
  commitments: LegalCommitmentCard[];
  tocGroups: LegalTocGroup[];
  children: React.ReactNode;
}

export default function LegalDocumentShell({
  activeDoc,
  eyebrow,
  title,
  subtitle,
  effectiveDate,
  lastUpdated,
  commitments,
  tocGroups,
  children,
}: LegalDocumentShellProps) {
  const allIds = tocGroups.flatMap((g) => g.items.map((i) => i.id));
  const [activeSection, setActiveSection] = useState<string>(allIds[0] || "");
  const [mobileTocOpen, setMobileTocOpen] = useState(false);

  useEffect(() => {
    if (typeof window === "undefined" || allIds.length === 0) return;

    const observer = new IntersectionObserver(
      (entries) => {
        const visible = entries
          .filter((entry) => entry.isIntersecting)
          .sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top);
        if (visible.length > 0) {
          setActiveSection(visible[0].target.id);
        }
      },
      {
        rootMargin: "-100px 0px -68% 0px",
        threshold: [0, 0.25, 0.5],
      }
    );

    allIds.forEach((id) => {
      const el = document.getElementById(id);
      if (el) observer.observe(el);
    });

    return () => observer.disconnect();
  }, [allIds.join(",")]);

  const activeLabel =
    tocGroups.flatMap((g) => g.items).find((i) => i.id === activeSection)?.label ||
    "Jump to section";

  return (
    <div className="min-h-screen bg-[#FAFAFB] text-slate-900 selection:bg-indigo-600 selection:text-white print:bg-white">
      {/* Skip Link */}
      <a
        href="#legal-main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-50 focus:rounded-lg focus:bg-indigo-600 focus:px-4 focus:py-2 focus:text-sm focus:font-semibold focus:text-white"
      >
        Skip to legal content
      </a>

      {/* Top Sticky Zoho-Style Legal Header */}
      <header className="sticky top-0 z-40 border-b border-slate-200/90 bg-white/95 backdrop-blur-md print:static print:border-b">
        <div className="mx-auto flex h-16 max-w-7xl items-center justify-between gap-4 px-4 sm:px-6 lg:px-8">
          <div className="flex items-center gap-3 min-w-0">
            <Link href="/showcase" className="flex items-center gap-2.5 group shrink-0">
              <Image
                src="/Serp%20Hawk%20Logo.png"
                alt="SERP Hawk"
                width={32}
                height={32}
                unoptimized
                className="rounded-md object-contain"
              />
              <span className="text-base font-bold tracking-tight text-slate-950">
                SERP Hawk
              </span>
            </Link>
            <span className="hidden sm:inline-block h-4 w-px bg-slate-300" />
            <span className="hidden sm:inline-flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-slate-500">
              Legal &amp; Compliance
            </span>
          </div>

          {/* Document Switcher + Actions */}
          <div className="flex items-center gap-2 sm:gap-3 print:hidden">
            <nav
              aria-label="Legal documents"
              className="inline-flex items-center rounded-xl bg-slate-100 p-1 border border-slate-200/80"
            >
              <Link
                href="/privacy"
                className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs sm:text-sm font-semibold transition-all ${
                  activeDoc === "privacy"
                    ? "bg-white text-indigo-700 shadow-sm ring-1 ring-slate-200/70"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                <ShieldCheck className="h-3.5 w-3.5 shrink-0" />
                <span>Privacy Policy</span>
              </Link>
              <Link
                href="/terms"
                className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs sm:text-sm font-semibold transition-all ${
                  activeDoc === "terms"
                    ? "bg-white text-indigo-700 shadow-sm ring-1 ring-slate-200/70"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                <FileText className="h-3.5 w-3.5 shrink-0" />
                <span>Terms of Service</span>
              </Link>
            </nav>

            <button
              type="button"
              onClick={() => window.print()}
              title="Print or Save as PDF"
              className="hidden md:inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50 hover:text-slate-950 transition cursor-pointer"
            >
              <Printer className="h-3.5 w-3.5" />
              <span>Print</span>
            </button>

            <Link
              href="/login"
              className="hidden sm:inline-flex items-center gap-1 rounded-lg bg-slate-900 px-3.5 py-1.5 text-xs sm:text-sm font-semibold text-white hover:bg-indigo-600 transition"
            >
              <span>Sign in</span>
            </Link>
          </div>
        </div>
      </header>

      {/* Zoho-Style Hero Banner & Commitment Cards */}
      <section className="border-b border-slate-200 bg-white">
        <div className="mx-auto max-w-7xl px-4 py-10 sm:px-6 sm:py-14 lg:px-8">
          <div className="max-w-3xl">
            <div className="inline-flex flex-wrap items-center gap-2 text-xs font-semibold text-indigo-700 mb-3">
              <span className="rounded-full bg-indigo-50 border border-indigo-200/80 px-3 py-1 tracking-wide uppercase">
                {eyebrow}
              </span>
              <span className="text-slate-400">•</span>
              <span className="text-slate-500 font-medium">
                Effective: {effectiveDate}
              </span>
              <span className="text-slate-400">•</span>
              <span className="text-slate-500 font-medium">
                Last Updated: {lastUpdated}
              </span>
            </div>

            <h1 className="text-3xl font-extrabold tracking-tight text-slate-950 sm:text-5xl">
              {title}
            </h1>
            <p className="mt-4 text-base sm:text-lg leading-relaxed text-slate-600">
              {subtitle}
            </p>
          </div>

          {/* 3-Column Zoho-Style Core Commitment / Highlights Strip */}
          <div className="mt-8 grid grid-cols-1 gap-4 sm:grid-cols-3">
            {commitments.map((card, idx) => (
              <div
                key={idx}
                className="rounded-2xl border border-slate-200/90 bg-[#F8FAFC] p-5 transition hover:border-indigo-200 hover:bg-indigo-50/30"
              >
                <div className="flex items-center gap-2 text-sm font-bold text-slate-900">
                  <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" />
                  <span>{card.title}</span>
                </div>
                <p className="mt-2 text-xs sm:text-sm leading-relaxed text-slate-600">
                  {card.description}
                </p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Mobile Collapsible Table of Contents */}
      <div className="sticky top-16 z-30 border-b border-slate-200 bg-white/95 backdrop-blur lg:hidden print:hidden">
        <div className="mx-auto max-w-7xl px-4 sm:px-6">
          <button
            type="button"
            onClick={() => setMobileTocOpen((prev) => !prev)}
            className="flex w-full items-center justify-between py-3 text-left text-sm font-semibold text-slate-800"
          >
            <span className="truncate pr-3">
              <span className="text-xs font-bold uppercase tracking-wider text-indigo-600 mr-2">
                Section:
              </span>
              {activeLabel}
            </span>
            <ChevronDown
              className={`h-4 w-4 shrink-0 text-slate-500 transition-transform ${
                mobileTocOpen ? "rotate-180" : ""
              }`}
            />
          </button>
          {mobileTocOpen && (
            <div className="max-h-80 overflow-y-auto border-t border-slate-100 pb-4 pt-2 space-y-4">
              {tocGroups.map((group) => (
                <div key={group.groupTitle}>
                  <p className="px-2 text-[11px] font-bold uppercase tracking-wider text-slate-400 mb-1">
                    {group.groupTitle}
                  </p>
                  <ul className="space-y-0.5">
                    {group.items.map((item) => (
                      <li key={item.id}>
                        <a
                          href={`#${item.id}`}
                          onClick={() => setMobileTocOpen(false)}
                          className={`block rounded-lg px-2.5 py-1.5 text-sm ${
                            activeSection === item.id
                              ? "bg-indigo-50 font-semibold text-indigo-700"
                              : "text-slate-600 hover:bg-slate-50 hover:text-slate-900"
                          }`}
                        >
                          {item.label}
                        </a>
                      </li>
                    ))}
                  </ul>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Main 2-Column Zoho Layout */}
      <div className="mx-auto max-w-7xl px-4 py-10 sm:px-6 lg:grid lg:grid-cols-[18rem_minmax(0,1fr)] lg:gap-12 lg:px-8 lg:py-14">
        {/* Left Sticky Sidebar Navigation */}
        <aside className="hidden lg:block print:hidden">
          <nav
            aria-label="Table of contents"
            className="sticky top-24 max-h-[calc(100vh-7rem)] overflow-y-auto pr-3 space-y-6"
          >
            {tocGroups.map((group) => (
              <div key={group.groupTitle}>
                <p className="mb-2 px-3 text-[11px] font-extrabold uppercase tracking-wider text-slate-400">
                  {group.groupTitle}
                </p>
                <ul className="space-y-0.5 border-l border-slate-200">
                  {group.items.map((item) => {
                    const isActive = activeSection === item.id;
                    return (
                      <li key={item.id}>
                        <a
                          href={`#${item.id}`}
                          className={`-ml-px block border-l-2 py-1.5 pl-3.5 pr-2 text-[13px] leading-snug transition-colors ${
                            isActive
                              ? "border-indigo-600 font-semibold text-indigo-700 bg-indigo-50/60 rounded-r-md"
                              : "border-transparent text-slate-600 hover:border-slate-300 hover:text-slate-950"
                          }`}
                        >
                          {item.label}
                        </a>
                      </li>
                    );
                  })}
                </ul>
              </div>
            ))}

            {/* Quick Legal Help Box */}
            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
              <div className="flex items-center gap-2 text-xs font-bold text-slate-900">
                <Lock className="h-3.5 w-3.5 text-indigo-600" />
                <span>Questions or Data Requests?</span>
              </div>
              <p className="mt-1.5 text-xs leading-relaxed text-slate-600">
                Reach our Privacy &amp; Legal team directly for DPAs, security reviews, or data rights requests.
              </p>
              <a
                href="mailto:privacy@serphawk.in"
                className="mt-2.5 inline-flex items-center gap-1 text-xs font-semibold text-indigo-600 hover:text-indigo-800"
              >
                <Mail className="h-3 w-3" />
                <span>privacy@serphawk.in</span>
              </a>
            </div>
          </nav>
        </aside>

        {/* Right Editorial Document Column */}
        <main
          id="legal-main-content"
          tabIndex={-1}
          className="min-w-0 max-w-3xl bg-white rounded-2xl border border-slate-200/90 p-6 sm:p-10 shadow-xs print:border-0 print:p-0 print:shadow-none"
        >
          <div className="space-y-10 text-[15px] leading-7 text-slate-700">
            {children}
          </div>
        </main>
      </div>

      {/* Zoho-Style Comprehensive Legal Footer */}
      <footer className="border-t border-slate-200 bg-white print:hidden">
        <div className="mx-auto max-w-7xl px-4 py-10 sm:px-6 lg:px-8">
          <div className="flex flex-col gap-6 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex items-center gap-3">
              <Image
                src="/Serp%20Hawk%20Logo.png"
                alt="SERP Hawk"
                width={28}
                height={28}
                unoptimized
                className="rounded-md object-contain"
              />
              <div>
                <p className="text-sm font-bold text-slate-900">
                  SERP Hawk CRM &amp; Business Suite
                </p>
                <p className="text-xs text-slate-500">
                  &copy; {new Date().getFullYear()} SERP Hawk. All rights reserved.
                </p>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-x-6 gap-y-2 text-xs sm:text-sm font-medium text-slate-600">
              <Link href="/privacy" className="hover:text-indigo-600 transition">
                Privacy Policy
              </Link>
              <Link href="/terms" className="hover:text-indigo-600 transition">
                Terms of Service
              </Link>
              <Link href="/product-guide" className="hover:text-indigo-600 transition">
                Product Overview
              </Link>
              <Link href="/showcase" className="hover:text-indigo-600 transition">
                Showcase
              </Link>
              <Link
                href="/signup"
                className="inline-flex items-center gap-1 text-indigo-600 font-semibold hover:text-indigo-700"
              >
                <span>Create Workspace</span>
                <ArrowUpRight className="h-3.5 w-3.5" />
              </Link>
            </div>
          </div>
        </div>
      </footer>
    </div>
  );
}

export function LegalPlainSummary({ children }: { children: React.ReactNode }) {
  return (
    <div className="my-4 rounded-xl border-l-4 border-indigo-600 bg-indigo-50/50 px-4 py-3 text-sm leading-relaxed text-slate-700">
      <span className="font-bold text-indigo-950 uppercase tracking-wider text-[11px] block mb-0.5">
        In Plain English
      </span>
      {children}
    </div>
  );
}

export function LegalPartBanner({
  partLabel,
  title,
  description,
}: {
  partLabel: string;
  title: string;
  description: string;
}) {
  return (
    <div className="rounded-xl bg-slate-900 text-white p-5 sm:p-6 my-2">
      <p className="text-[11px] font-bold uppercase tracking-widest text-indigo-300">
        {partLabel}
      </p>
      <h2 className="mt-1 text-xl sm:text-2xl font-bold tracking-tight text-white">
        {title}
      </h2>
      <p className="mt-1.5 text-xs sm:text-sm leading-relaxed text-slate-300">
        {description}
      </p>
    </div>
  );
}

export function LegalSection({
  id,
  title,
  children,
}: {
  id: string;
  title: string;
  children: React.ReactNode;
}) {
  return (
    <section
      id={id}
      className="scroll-mt-28 border-t border-slate-200/80 pt-8 first:border-t-0 first:pt-0"
    >
      <h3 className="text-xl font-bold tracking-tight text-slate-950 mb-3 flex items-center gap-2">
        <span>{title}</span>
      </h3>
      <div className="space-y-3.5">{children}</div>
    </section>
  );
}
