import fs from "node:fs";
import http from "node:http";
import https from "node:https";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const dist = path.resolve(here, "dist");
const port = Number(process.env.PORT || 10000);
const apiUpstream = new URL(process.env.API_UPSTREAM || "");
if (!["http:", "https:"].includes(apiUpstream.protocol) || !apiUpstream.hostname) {
  throw new Error("API_UPSTREAM must be the public URL of the Auralink API service.");
}

const mime = {
  ".css": "text/css; charset=utf-8", ".html": "text/html; charset=utf-8", ".ico": "image/x-icon",
  ".jpeg": "image/jpeg", ".jpg": "image/jpeg", ".js": "text/javascript; charset=utf-8",
  ".json": "application/json; charset=utf-8", ".png": "image/png", ".svg": "image/svg+xml",
  ".txt": "text/plain; charset=utf-8", ".webp": "image/webp", ".woff": "font/woff",
  ".woff2": "font/woff2",
};

function securityHeaders(response) {
  response.setHeader("X-Content-Type-Options", "nosniff");
  response.setHeader("X-Frame-Options", "DENY");
  response.setHeader("Referrer-Policy", "strict-origin-when-cross-origin");
  response.setHeader("Permissions-Policy", "camera=(), microphone=(self), geolocation=()");
  response.setHeader("Content-Security-Policy", "default-src 'self'; base-uri 'self'; object-src 'none'; frame-ancestors 'none'; form-action 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self' https: wss:; media-src 'self' blob: data: https:");
}

function proxyApi(request, response, requestPath) {
  const upstream = new URL(requestPath, apiUpstream);
  const transport = upstream.protocol === "https:" ? https : http;
  const headers = { ...request.headers, host: upstream.host };
  delete headers.connection;
  const proxy = transport.request(upstream, { method: request.method, headers }, (upstreamResponse) => {
    response.writeHead(upstreamResponse.statusCode || 502, upstreamResponse.headers);
    upstreamResponse.pipe(response);
  });
  proxy.setTimeout(60_000, () => proxy.destroy(new Error("API request timed out")));
  proxy.on("error", () => {
    if (!response.headersSent) response.writeHead(502, { "Content-Type": "application/json" });
    response.end('{"error":{"code":"upstream_unavailable","message":"The API is temporarily unavailable."}}');
  });
  request.pipe(proxy);
}

const server = http.createServer((request, response) => {
  securityHeaders(response);
  const incoming = new URL(request.url || "/", "http://local.invalid");
  if (incoming.origin !== "http://local.invalid") {
    response.writeHead(400);
    response.end();
    return;
  }
  const pathname = incoming.pathname;
  if (pathname === "/api" || pathname.startsWith("/api/")) {
    proxyApi(request, response, `${pathname}${incoming.search}`);
    return;
  }
  if (pathname === "/healthz") {
    response.writeHead(200, { "Content-Type": "text/plain; charset=utf-8", "Cache-Control": "no-store" });
    response.end("ok");
    return;
  }
  if (request.method !== "GET" && request.method !== "HEAD") {
    response.writeHead(405, { Allow: "GET, HEAD" });
    response.end();
    return;
  }

  let decoded;
  try { decoded = decodeURIComponent(pathname); } catch {
    response.writeHead(400);
    response.end();
    return;
  }
  const candidate = path.resolve(dist, `.${decoded}`);
  if (candidate !== dist && !candidate.startsWith(`${dist}${path.sep}`)) {
    response.writeHead(404);
    response.end();
    return;
  }
  let file = candidate;
  if (fs.existsSync(file) && fs.statSync(file).isDirectory()) file = path.join(file, "index.html");
  if (!fs.existsSync(file) || !fs.statSync(file).isFile()) {
    file = path.extname(decoded) ? "" : path.join(dist, "index.html");
  }
  if (!file || !fs.existsSync(file)) {
    response.writeHead(404);
    response.end();
    return;
  }
  response.setHeader("Content-Type", mime[path.extname(file).toLowerCase()] || "application/octet-stream");
  response.setHeader("Cache-Control", file.includes(`${path.sep}assets${path.sep}`)
    ? "public, max-age=31536000, immutable" : "no-cache");
  const stream = fs.createReadStream(file);
  stream.on("error", () => { if (!response.headersSent) response.writeHead(500); response.end(); });
  if (request.method === "HEAD") {
    response.writeHead(200);
    response.end();
  } else {
    stream.pipe(response);
  }
});

server.listen(port, "0.0.0.0");
