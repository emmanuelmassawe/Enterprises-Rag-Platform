import "server-only";
import { z } from "zod";

const apiCredentialSchema = z.object({ api_key: z.string().min(1).max(256), role: z.enum(["viewer", "editor", "admin"]) }).strict();
const directorySchema = z.record(z.string().email(), apiCredentialSchema);
const keyPattern = /^rag\.[0-9a-f-]{36}\.[0-9a-f-]{36}\.[A-Za-z0-9_-]{32,}$/i;

export type WebIdentity = z.infer<typeof apiCredentialSchema> & { email: string };

function readDirectory(): Record<string, z.infer<typeof apiCredentialSchema>> {
  const raw = process.env.WEB_IDENTITY_DIRECTORY_JSON;
  if (!raw) return {};
  let parsed: unknown;
  try { parsed = JSON.parse(raw); }
  catch { throw new Error("WEB_IDENTITY_DIRECTORY_JSON must be valid JSON"); }
  const directory = directorySchema.parse(parsed);
  const credentials = Object.values(directory).map((identity) => identity.api_key);
  if (new Set(credentials).size !== credentials.length) throw new Error("Each approved Google identity must have its own API key");
  for (const identity of Object.values(directory)) {
    if (!keyPattern.test(identity.api_key)) throw new Error("The mapped workspace credential is malformed");
  }
  return directory;
}

export function identityForEmail(email: string): WebIdentity | null {
  const normalized = email.trim().toLowerCase();
  const match = Object.entries(readDirectory()).find(([address]) => address.toLowerCase() === normalized);
  return match ? { email: match[0].toLowerCase(), ...match[1] } : null;
}

// Backend-managed identities (granted from the admin UI) resolve through the
// lookup endpoint. Successful answers are cached briefly to avoid a Render
// round-trip on every request; failures are never cached, so revoking a person
// takes effect on their next request.
const backendCache = new Map<string, { identity: WebIdentity; expires: number }>();

async function backendIdentity(email: string): Promise<WebIdentity | null> {
  const cached = backendCache.get(email);
  if (cached && cached.expires > Date.now()) return cached.identity;
  // Trim defensively: dashboard pastes often carry a stray newline/space.
  const lookup = process.env.RAG_IDENTITY_LOOKUP_TOKEN?.trim();
  const base = process.env.RAG_API_URL?.trim();
  if (!lookup || !base) {
    console.error("[identity] lookup skipped: RAG_IDENTITY_LOOKUP_TOKEN or RAG_API_URL unset");
    return null;
  }
  try {
    const response = await fetch(`${base}/v1/web/identity?email=${encodeURIComponent(email)}`, {
      headers: { authorization: `Bearer ${lookup}` },
      signal: AbortSignal.timeout(6_000),
      cache: "no-store",
    });
    if (!response.ok) {
      // Surface the reason in Vercel Function Logs (403 = token mismatch/unset
      // on Render, 404 = email not granted, 5xx = Render-side trouble).
      console.error(`[identity] lookup rejected: HTTP ${response.status} for ${email}`);
      return null;
    }
    const data = (await response.json()) as { email: string; role: WebIdentity["role"]; api_key: string };
    const identity: WebIdentity = { email: data.email, role: data.role, api_key: data.api_key };
    backendCache.set(email, { identity, expires: Date.now() + 60_000 });
    return identity;
  } catch (error) {
    console.error(
      `[identity] lookup unreachable for ${email}: ${error instanceof Error ? error.message : String(error)}`
    );
    return null;
  }
}

// Static environment directory first (bootstrap), backend People tab second.
export async function resolveIdentity(email: string): Promise<WebIdentity | null> {
  return identityForEmail(email) ?? (await backendIdentity(email));
}
