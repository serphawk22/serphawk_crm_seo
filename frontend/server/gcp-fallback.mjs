import https from "node:https";
import { isIPv4 } from "node:net";
import { Readable } from "node:stream";

const facilitatorPrefix = "/facilitator/api/v1";

export function isFacilitatorApi(path) {
  return path === facilitatorPrefix || path.startsWith(`${facilitatorPrefix}/`);
}

export function isGcpClientFileRead(method, path) {
  return (method === "GET" || method === "HEAD") && /^\/clients\/\d+\/files(?:\/\d+\/content)?$/.test(path);
}

// Keep aligned with the public provider route on the GCP frontend. GCP also
// checks the method, path and provider credential before the request can act.
const providerRoutes = [
  ["POST", /^\/voice-agent\/twilio\/(?:answer|gather|reply|wait|resume|dial-complete|status|dial|hangup|recording)\/\d+$/],
  ["GET", /^\/voice-agent\/twilio\/audio\/[A-Za-z0-9_-]+\.mp3$/],
  ["POST", /^\/facilitator\/api\/v1\/public\/webhooks\/recall$/],
  ["GET", /^\/webhook\/track-email-open$/],
  ["POST", /^\/webhook\/track-email-reply$/],
  ["GET", /^\/auth\/google\/callback$/],
  ["GET", /^\/(?:api\/)?leads\/webhook$/],
  ["POST", /^\/(?:api\/)?leads\/webhook$/],
  ["POST", /^\/leads\/intake$/],
];

export function isGcpProviderRoute(method, path) {
  return providerRoutes.some(([allowed, pattern]) => method === allowed && pattern.test(path));
}

const browserHeaders = ["authorization", "cookie", "origin", "content-type", "accept", "range"];
const providerHeaders = ["content-type", "accept", "range", "x-api-key", "x-twilio-signature",
  "webhook-id", "webhook-signature", "webhook-timestamp", "svix-id", "svix-signature", "svix-timestamp"];
const responseHeaders = ["cache-control", "content-type", "content-disposition", "content-range",
  "accept-ranges", "retry-after", "set-cookie", "location", "content-security-policy", "x-content-type-options"];

export function fetchGcpEdge(request, address, host, target, body, provider = false) {
  const url = new URL(target, `https://${host}`);
  if (!isIPv4(address) || url.host !== host || url.pathname + url.search !== target ||
      /%2f|%5c/i.test(url.pathname) || /[\\]/.test(url.pathname)) {
    throw new Error("Invalid GCP fallback address or path");
  }
  const headers = { host };
  for (const name of provider ? providerHeaders : browserHeaders) {
    const value = request.headers.get(name);
    if (value) headers[name] = value;
  }
  if (body.length) headers["content-length"] = String(body.length);
  // Route to the existing GCP HTTPS frontend even when public DNS points to
  // Vercel. TLS and HTTP both use the original CRM tenant hostname.
  return new Promise((resolve, reject) => {
    const upstream = https.request({ hostname: address, servername: host, method: request.method,
      path: target, headers, signal: request.signal }, response => {
      const status = response.statusCode || 502;
      const output = new Headers({ "Cache-Control": "private, no-store" });
      for (const name of responseHeaders) {
        const value = response.headers[name];
        if (Array.isArray(value)) value.forEach(item => output.append(name, item));
        else if (value) output.set(name, value);
      }
      const noBody = request.method === "HEAD" || [204, 205, 304].includes(status);
      if (noBody) response.resume();
      resolve(new Response(noBody ? null : Readable.toWeb(response), { status, headers: output }));
    });
    upstream.setTimeout(30_000, () => upstream.destroy(new Error("GCP edge timed out")));
    upstream.once("error", reject);
    upstream.end(body.length ? body : undefined);
  });
}
