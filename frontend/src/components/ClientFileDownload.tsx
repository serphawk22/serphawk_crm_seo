"use client";

import { useState } from "react";
import { Download } from "lucide-react";
import { API_BASE_URL } from "@/config";

type Props = { downloadPath?: string | null; href: string; filename: string; className: string };

export default function ClientFileDownload({ downloadPath, href, filename, className }: Props) {
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);
  if (!downloadPath) {
    if (!/^(?:https?:\/\/|\/(?![\/\\]))/i.test(href)) return null;
    return <a href={href} target="_blank" rel="noopener noreferrer" aria-label={`Download ${filename}`} className={className}><Download size={15} /></a>;
  }
  async function download() {
    setPending(true);
    setError("");
    try {
      if (!/^\/clients\/\d+\/files\/\d+\/content$/.test(downloadPath || "")) throw new Error();
      const response = await fetch(API_BASE_URL + downloadPath, { cache: "no-store" });
      if (!response.ok) throw new Error();
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement("a");
      link.href = url;
      link.download = filename;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch {
      setError("File download failed. Please try again.");
    } finally {
      setPending(false);
    }
  }
  return <><button type="button" onClick={download} disabled={pending} aria-label={`Download ${filename}`} className={className}><Download size={15} /></button>
    {error && <span role="alert">{error}</span>}</>;
}
