import NextAuth from "next-auth";
import Credentials from "next-auth/providers/credentials";
import Google from "next-auth/providers/google";
import { identityForEmail, resolveIdentity } from "@/lib/server/identity-directory";

// E2E-only escape hatch: when AUTH_TEST_LOGIN=true the login page offers an
// email form that signs in through a credentials provider instead of Google.
// The address must already exist in the static identity directory and end in
// @e2e.test, so the flag alone can never mint access. NEVER set this on
// Vercel or any shared environment.
const testLoginEnabled = process.env.AUTH_TEST_LOGIN === "true";

export const { handlers, auth, signIn, signOut } = NextAuth({
  providers: [
    Google,
    ...(testLoginEnabled
      ? [
          Credentials({
            id: "credentials",
            credentials: { email: { label: "Email", type: "email" } },
            authorize: (credentials) => {
              const raw = credentials?.email;
              const email = typeof raw === "string" ? raw.trim().toLowerCase() : "";
              if (!email.endsWith("@e2e.test")) return null;
              const identity = identityForEmail(email);
              return identity ? { id: email, email, name: "E2E tester" } : null;
            },
          }),
        ]
      : []),
  ],
  trustHost: process.env.AUTH_TRUST_HOST === "true",
  pages: { signIn: "/en/login" },
  session: { strategy: "jwt", maxAge: 8 * 60 * 60 },
  callbacks: {
    async signIn({ user, account, profile }) {
      if (account?.provider === "credentials") {
        return testLoginEnabled && Boolean(user.email?.endsWith("@e2e.test"));
      }
      if (account?.provider !== "google" || !user.email) return false;
      const googleProfile = profile as { email_verified?: boolean } | undefined;
      if (googleProfile?.email_verified !== true) return false;
      // Approved either from the static directory or by a People-tab grant.
      return (await resolveIdentity(user.email)) !== null;
    },
    async session({ session }) {
      if (session.user) {
        session.user.name = session.user.name?.slice(0, 160) ?? "Workspace member";
        session.user.email = session.user.email?.toLowerCase() ?? null;
      }
      return session;
    },
  },
});