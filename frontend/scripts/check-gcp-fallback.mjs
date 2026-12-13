import assert from "node:assert/strict";
import { EventEmitter } from "node:events";
import https from "node:https";
import { Readable } from "node:stream";
import { test } from "node:test";
import { fetchGcpEdge, isFacilitatorApi, isGcpClientFileRead, isGcpProviderRoute } from "../server/gcp-fallback.mjs";

const host = "fixture.crm.serphawk.in";
const edge = "192.0.2.1";

function simulateEdge(context, check, status, headers, bytes = "") {
  context.mock.method(https, "request", (options, receive) => {
    const outgoing = new EventEmitter();
    outgoing.setTimeout = () => {};
    outgoing.end = body => {
      check(options, body);
      const incoming = Readable.from([Buffer.from(bytes)]);
      Object.assign(incoming, { statusCode: status, headers });
      receive(incoming);
    };
    return outgoing;
  });
}

test("the fallback scopes Facilitator, private reads and provider routes", () => {
  assert.equal(isFacilitatorApi("/facilitator/api/v1/auth/me"), true);
  assert.equal(isFacilitatorApi("/facilitator/api/v10/auth/me"), false);
  assert.equal(isFacilitatorApi("/leads"), false);
  assert.equal(isGcpClientFileRead("GET", "/clients/3/files"), true);
  assert.equal(isGcpClientFileRead("HEAD", "/clients/3/files/6/content"), true);
  assert.equal(isGcpClientFileRead("DELETE", "/clients/3/files/6/content"), false);
  assert.equal(isGcpClientFileRead("GET", "/clients/3/files/6/other"), false);
  assert.equal(isGcpProviderRoute("POST", "/facilitator/api/v1/public/webhooks/recall"), true);
  assert.equal(isGcpProviderRoute("GET", "/facilitator/api/v1/public/webhooks/recall"), false);
  assert.equal(isGcpProviderRoute("POST", "/facilitator/api/v1/auth/me"), false);
  assert.equal(isGcpProviderRoute("POST", "/voice-agent/twilio/status/123"), true);
  assert.equal(isGcpProviderRoute("POST", "/voice-agent/twilio/status/foo"), false);
});

test("a signed-in request keeps the tenant host and selected request and response headers", async context => {
  const request = new Request(`https://${host}/api/backend/facilitator/api/v1/meetings?id=3`, {
    method: "POST", body: "fixture", headers: { origin: `https://${host}`, authorization: "Bearer fixture",
      cookie: "session=fixture", "x-company-host": "other.invalid", "x-serverless-authorization": "untrusted" },
  });
  simulateEdge(context, (options, body) => {
    assert.equal(options.hostname, edge);
    assert.equal(options.servername, host);
    assert.equal(options.path, "/api/backend/facilitator/api/v1/meetings?id=3");
    assert.equal(options.headers.host, host);
    assert.equal(options.headers.authorization, "Bearer fixture");
    assert.equal(options.headers.cookie, "session=fixture");
    assert.equal(options.headers.origin, `https://${host}`);
    assert.equal(options.headers["x-company-host"], undefined);
    assert.equal(options.headers["x-serverless-authorization"], undefined);
    assert.equal(body.toString(), "fixture");
  }, 200, { "set-cookie": ["first=fixture; Secure", "second=fixture; Secure"], "x-content-type-options": "nosniff" }, "response");
  const response = await fetchGcpEdge(request, edge, host, "/api/backend/facilitator/api/v1/meetings?id=3", Buffer.from("fixture"));
  assert.equal(await response.text(), "response");
  assert.deepEqual(response.headers.getSetCookie(), ["first=fixture; Secure", "second=fixture; Secure"]);
  assert.equal(response.headers.get("x-content-type-options"), "nosniff");
  assert.equal(response.headers.get("cache-control"), "private, no-store");
});

test("provider callbacks forward raw bytes and signatures without forwarding browser credentials", async context => {
  const path = "/api/provider/facilitator/api/v1/public/webhooks/recall";
  const raw = Buffer.from('{ "message": "fixture" }\n');
  const request = new Request(`https://${host}${path}`, { method: "POST", body: raw,
    headers: { "content-type": "application/json", "svix-id": "fixture-id", "svix-signature": "fixture-sig",
      "svix-timestamp": "1700000000", authorization: "Bearer ignored", cookie: "ignored=1" },
  });
  simulateEdge(context, (options, body) => {
    assert.equal(options.headers["svix-id"], "fixture-id");
    assert.equal(options.headers["svix-signature"], "fixture-sig");
    assert.equal(options.headers["svix-timestamp"], "1700000000");
    assert.equal(options.headers.authorization, undefined);
    assert.equal(options.headers.cookie, undefined);
    assert.deepEqual(body, raw);
  }, 204, {});
  const response = await fetchGcpEdge(request, edge, host, path, raw, true);
  assert.equal(response.status, 204);
  assert.equal(await response.text(), "");
});

test("the edge stays pinned and never follows a signed download redirect", async context => {
  const request = new Request(`https://${host}/api/backend/clients/3/files/6/content`, { headers: { range: "bytes=0-15" } });
  assert.throws(() => fetchGcpEdge(request, "other.invalid", host, "/api/backend/clients/3/files/6/content", Buffer.alloc(0)));
  assert.throws(() => fetchGcpEdge(request, edge, host, "//other.invalid/file", Buffer.alloc(0)));
  assert.throws(() => fetchGcpEdge(request, edge, host, "/api/backend/clients%2f3/files", Buffer.alloc(0)));
  simulateEdge(context, (options) => assert.equal(options.headers.range, "bytes=0-15"), 302,
    { location: "https://storage.example.invalid/signed-fixture" });
  const response = await fetchGcpEdge(request, edge, host, "/api/backend/clients/3/files/6/content", Buffer.alloc(0));
  assert.equal(response.status, 302);
  assert.equal(response.headers.get("location"), "https://storage.example.invalid/signed-fixture");
  await response.text();
});
