import assert from 'node:assert/strict';
import fs from 'node:fs';
import { createRequire } from 'node:module';
import path from 'node:path';
import vm from 'node:vm';

const require = createRequire(import.meta.url);
const ts = require('typescript');

const root = path.resolve(import.meta.dirname, '..');
const proxyPath = path.join(root, 'src/lib/companyProxy.ts');
const proxyRequire = createRequire(proxyPath);
const tsSource = fs.readFileSync(proxyPath, 'utf8');

const compiled = ts.transpileModule(tsSource, {
  compilerOptions: {
    module: ts.ModuleKind.CommonJS,
    target: ts.ScriptTarget.ES2022,
    esModuleInterop: true,
  },
}).outputText;

const mod = { exports: {} };
const config = { exports: {} };
vm.runInNewContext(ts.transpileModule(fs.readFileSync(path.join(root, 'src/lib/companyConfig.ts'), 'utf8'), {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
}).outputText, { exports: config.exports });
const customRequire = (id) => {
  if (id === 'server-only') return {};
  if (id === '@/lib/companyConfig') return config.exports;
  if (id === 'next/server') return {};
  return proxyRequire(id);
};

const fetchCalls = [];
let mockFetchImpl = null;
const sandboxFetch = async (url, init) => {
  fetchCalls.push({ url: String(url), init });
  return mockFetchImpl(url, init);
};

vm.runInNewContext(compiled, {
  module: mod,
  exports: mod.exports,
  require: customRequire,
  process: {
    env: {
      NODE_ENV: 'test',
      BACKEND_URL: 'http://127.0.0.1:8000',
      COMPANY_PROXY_SECRET: 'fixture-secret',
    },
  },
  fetch: sandboxFetch,
  Headers,
  Response,
  URL,
  Buffer,
  Uint8Array,
});

const { companyFetch } = mod.exports;
const { crmHostKind } = config.exports;
assert.equal(crmHostKind('approach.crm.serphawk.in'), 'tenant');
assert.equal(crmHostKind('approach.serphawk.in'), null);
assert.equal(crmHostKind('other.approach.crm.serphawk.in'), null);

function makeRequest(targetPath = '/facilitator/api/v1/public/exports/tok-123') {
  return {
    method: 'GET',
    headers: new Headers({ host: 'crm.serphawk.in', accept: 'application/json' }),
    nextUrl: { pathname: `/api/backend${targetPath}`, search: '' },
  };
}

{
  const request = makeRequest();
  request.headers.set('host', 'approach.crm.serphawk.in');
  mockFetchImpl = async (_url, init) => {
    assert.equal(init.headers.get('x-company-host'), 'approach.crm.serphawk.in');
    assert.match(init.headers.get('x-company-signature'), /^[0-9a-f]{64}$/);
    return new Response('{}');
  };
  assert.equal((await companyFetch(request, '/health')).status, 200);
  request.headers.set('host', 'approach.serphawk.in');
  mockFetchImpl = () => { throw new Error('Retired host reached backend'); };
  assert.equal((await companyFetch(request, '/health')).status, 404);
}

// Test A: 302 redirect preserves exact Location and status
{
  fetchCalls.length = 0;
  const signedUrl = 'https://storage.googleapis.com/fac-bucket/exports/1/u/r.csv?X-Goog-Algorithm=GOOG4-RSA-SHA256&X-Goog-Signature=deadbeef';
  mockFetchImpl = async () =>
    new Response(null, {
      status: 302,
      headers: {
        location: signedUrl,
        'cache-control': 'no-store',
      },
    });

  const res = await companyFetch(makeRequest(), '/facilitator/api/v1/public/exports/tok-123');
  assert.equal(res.status, 302);
  assert.equal(res.headers.get('location'), signedUrl);
  assert.equal(res.headers.get('cache-control'), 'no-store');
  assert.equal(fetchCalls.length, 1);
  assert.equal(fetchCalls[0].init.redirect, 'manual');
}

// Test B: 307 and 308 redirects preserve Location
for (const status of [307, 308]) {
  fetchCalls.length = 0;
  const target = `http://localhost:9000/facilitator/exports/1/r.csv?X-Amz-Signature=sig${status}`;
  mockFetchImpl = async () =>
    new Response(null, {
      status,
      headers: { location: target },
    });

  const res = await companyFetch(makeRequest(), '/facilitator/api/v1/public/exports/tok-123');
  assert.equal(res.status, status);
  assert.equal(res.headers.get('location'), target);
  assert.equal(fetchCalls.length, 1);
  assert.equal(fetchCalls[0].init.redirect, 'manual');
}

// Test C: Normal 200 API response preserves content-type/content-disposition and does not forward Location
{
  fetchCalls.length = 0;
  mockFetchImpl = async () =>
    new Response(JSON.stringify({ ok: true }), {
      status: 200,
      headers: {
        'content-type': 'application/json',
        'content-disposition': 'attachment; filename="summary.csv"',
        location: 'https://should-not-forward.example/',
      },
    });

  const res = await companyFetch(makeRequest('/facilitator/api/v1/reports/summary'), '/facilitator/api/v1/reports/summary');
  assert.equal(res.status, 200);
  assert.equal(res.headers.get('content-type'), 'application/json');
  assert.equal(res.headers.get('content-disposition'), 'attachment; filename="summary.csv"');
  assert.equal(res.headers.get('location'), null);
  assert.deepEqual(await res.json(), { ok: true });
}

// Test D: Verify redirect: "manual" is always passed and proxy never follows redirects automatically
{
  assert.equal(fetchCalls.every((c) => c.init.redirect === 'manual'), true);
}

// Public products must use the existing backend and signed company context.
{
  const routePath = path.join(root, 'src/app/api/public-products/route.ts');
  const route = { exports: {} };
  vm.runInNewContext(ts.transpileModule(fs.readFileSync(routePath, 'utf8'), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText, {
    exports: route.exports,
    require: (id) => id === '@/lib/companyProxy' ? mod.exports : customRequire(id),
  });

  const request = makeRequest('/public-products');
  request.headers.set('host', 'approach.crm.serphawk.in');
  const products = { products: [{ name: 'Fixture service' }] };
  fetchCalls.length = 0;
  mockFetchImpl = async (url, init) => {
    assert.equal(String(url), 'http://127.0.0.1:8000/products');
    assert.equal(init.method, 'GET');
    assert.equal(init.headers.get('x-company-host'), 'approach.crm.serphawk.in');
    assert.match(init.headers.get('x-company-signature'), /^[0-9a-f]{64}$/);
    return Response.json(products);
  };
  assert.deepEqual(await (await route.exports.GET(request)).json(), products);
  assert.equal(fetchCalls.length, 1);

  mockFetchImpl = async () => new Response(null, { status: 403 });
  assert.equal((await route.exports.GET(request)).status, 403);
  request.headers.set('host', 'unknown.example');
  assert.equal((await route.exports.GET(request)).status, 404);
  assert.equal(fetchCalls.length, 2, 'A non-CRM hostname must never reach the backend');
}

console.log('COMPANY_PROXY_REDIRECT_TESTS_OK');
