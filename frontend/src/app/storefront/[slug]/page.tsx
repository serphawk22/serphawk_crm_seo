"use client";

import React, { use } from "react";
import PublicStorefront from "@/components/PublicStorefront";

export default function StorefrontSlugPage({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = use(params);
  return <PublicStorefront storeSlug={decodeURIComponent(slug)} />;
}
