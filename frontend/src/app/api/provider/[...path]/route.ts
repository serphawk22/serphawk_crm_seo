import { NextRequest } from "next/server";
import { gcpFallbackFetch } from "@/lib/companyProxy";
import { isGcpProviderRoute } from "../../../../../server/gcp-fallback.mjs";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

async function callback(request: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  const { path } = await context.params;
  if (!isGcpProviderRoute(request.method, "/" + path.join("/"))) return new Response(null, { status: 404 });
  const max = 2 * 1024 * 1024;
  if (Number(request.headers.get("content-length")) > max) return new Response(null, { status: 413 });
  const reader = request.body?.getReader();
  const chunks: Uint8Array[] = [];
  let size = 0;
  if (reader) {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      size += value.byteLength;
      if (size > max) {
        await reader.cancel();
        return new Response(null, { status: 413 });
      }
      chunks.push(value);
    }
  }
  return gcpFallbackFetch(request, request.nextUrl.pathname + request.nextUrl.search, Buffer.concat(chunks), true);
}

export { callback as GET, callback as POST };
