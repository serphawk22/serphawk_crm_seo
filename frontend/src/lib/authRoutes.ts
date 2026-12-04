import { COMPANY_BASE_DOMAIN } from "@/lib/companyConfig";

export const platformOrigin = `https://${COMPANY_BASE_DOMAIN}`;
export const platformLogin = `${platformOrigin}/login`;

export function isPublicPage(path: string | null | undefined) {
  if (!path) return false;
  // Explicit public pages
  if (
    [
      "/",
      "/login",
      "/signup",
      "/register",
      "/forgot-password",
      "/reset-password",
      "/showcase",
      "/demo_showcase",
      "/leadformpage",
      "/demo",
      "/demo-account",
      "/product-guide",
      "/privacy",
      "/privacy-policy",
      "/terms",
      "/terms-of-service",
      "/terms-and-conditions",
      "/shop",
      "/storefront",
      "/blogs"
    ].includes(path)
    || path.startsWith("/p/")
    || path.startsWith("/proposals/")
    || path.startsWith("/storefront/")
  ) {
    return true;
  }

  // Public blog viewing routes: /blogs/[slug]
  // Note: /blogs/create and /blogs/edit are authoring routes and require login
  if (path.startsWith("/blogs/") && !path.startsWith("/blogs/create") && !path.startsWith("/blogs/edit")) {
    return true;
  }

  return false;
}

export function loginError(detail: unknown, fallback: string) {
  if (detail && typeof detail === "object" && "code" in detail && detail.code === "wrong_company") {
    return { wrongCompany: true, message: "This account belongs to another workspace. Redirecting to serphawk.in to sign in." };
  }
  return { wrongCompany: false, message: typeof detail === "string" ? detail : fallback };
}

export function postAuthDestination(role?: string | null, isNewUser?: boolean) {
  if (isNewUser) return "/onboarding";
  if (role === "Supplier") return "/supplier";
  if (role === "SalesManager") return "/clients";
  if (role === "Student") return "/learning";
  if (role === "Instructor") return "/teaching";
  return "/";
}

export function requiresRedirectGoogleSso(hostname?: string | null) {
  if (!hostname) return false;
  const host = hostname.toLowerCase();
  if (host === COMPANY_BASE_DOMAIN || host === `www.${COMPANY_BASE_DOMAIN}` || host === "localhost" || host === "127.0.0.1") {
    return false;
  }
  return host.endsWith(`.${COMPANY_BASE_DOMAIN}`) || host.endsWith(".localhost");
}
