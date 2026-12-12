const encoder = new TextEncoder();
const bytes = (value) =>
  typeof value === "string" ? encoder.encode(value) : value;
const hex = (value) =>
  Array.from(new Uint8Array(value), (b) =>
    b.toString(16).padStart(2, "0"),
  ).join("");
export async function digest(value) {
  return hex(await crypto.subtle.digest("SHA-256", bytes(value)));
}
export async function mac(secret, value) {
  const key = await crypto.subtle.importKey(
    "raw",
    encoder.encode(secret),
    { name: "HMAC", hash: "SHA-256" },
    false,
    ["sign"],
  );
  return hex(await crypto.subtle.sign("HMAC", key, encoder.encode(value)));
}
export async function sign(
  secret,
  method,
  path,
  body,
  { lease = "", visitor = "", ip = "" } = {},
  now = Date.now() / 1000,
) {
  const timestamp = String(Math.floor(now));
  return new Headers({
    "x-gateway-time": timestamp,
    "x-gateway-lease": lease,
    "x-gateway-visitor": visitor,
    "x-gateway-ip": ip,
    "x-gateway-signature": await mac(
      secret,
      [timestamp, method, path, await digest(body), lease, visitor, ip].join(
        "\n",
      ),
    ),
  });
}
export async function verify(
  secret,
  method,
  path,
  body,
  headers,
  now = Date.now() / 1000,
) {
  if (
    !secret ||
    !headers.get("x-gateway-time") ||
    Math.abs(now - Number(headers.get("x-gateway-time"))) > 30
  )
    return false;
  const expected = await sign(
    secret,
    method,
    path,
    body,
    {
      lease: headers.get("x-gateway-lease") || "",
      visitor: headers.get("x-gateway-visitor") || "",
      ip: headers.get("x-gateway-ip") || "",
    },
    Number(headers.get("x-gateway-time")),
  );
  const a = expected.get("x-gateway-signature"),
    b = headers.get("x-gateway-signature") || "";
  if (a.length !== b.length) return false;
  let difference = 0;
  for (let i = 0; i < a.length; i++)
    difference |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return difference === 0;
}
