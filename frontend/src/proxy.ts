import { NextRequest, NextResponse } from "next/server";
import { crmHostKind, localCrmHost, requestHostname } from "@/lib/companyConfig";
export function proxy(request: NextRequest) {
  const host = requestHostname(request.headers.get("host"));
  const local = process.env.NODE_ENV !== "production" && localCrmHost(host);
  if (!local && !crmHostKind(host, process.env.CRM_ALLOW_LEGACY_HOSTS === "1")) {
    return new NextResponse("Company unavailable", { status: 404 });
  }
  return NextResponse.next();
}
export const config = { matcher: ["/((?!_next/static|_next/image|favicon.ico).*)"] };
