"use client";

import React, { Suspense } from "react";
import { useSearchParams } from "next/navigation";
import PublicStorefront from "@/components/PublicStorefront";

function StorefrontRootInner() {
  const searchParams = useSearchParams();
  const storeParam = searchParams.get("store") || undefined;
  return <PublicStorefront storeSlug={storeParam} />;
}

export default function StorefrontPage() {
  return (
    <Suspense fallback={<div className="min-h-screen bg-slate-50 dark:bg-zinc-950" />}>
      <StorefrontRootInner />
    </Suspense>
  );
}
