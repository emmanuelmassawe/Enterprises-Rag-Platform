"use client";

import { useState } from "react";
import { signIn } from "next-auth/react";

// Rendered only when AUTH_TEST_LOGIN=true (see web/src/auth.ts). Keeps the
// Google sign-in button untouched for real environments.
export default function TestLoginForm({ locale }: { locale: string }) {
  const [email, setEmail] = useState("admin@e2e.test");
  const [pending, setPending] = useState(false);
  return (
    <form
      data-testid="e2e-login"
      className="mt-6 max-w-sm rounded-2xl border border-dashed border-line bg-panel-soft p-4"
      onSubmit={(event) => {
        event.preventDefault();
        setPending(true);
        void signIn("credentials", { email, redirectTo: `/${locale}` });
      }}
    >
      <p className="text-[11px] font-semibold uppercase tracking-[.18em] text-muted">
        E2E test login · local and CI only
      </p>
      <label className="mt-3 block text-xs font-semibold">
        Email
        <input
          data-testid="e2e-email"
          type="email"
          required
          maxLength={320}
          value={email}
          onChange={(event) => setEmail(event.target.value)}
          className="field mt-1.5 w-full text-sm"
        />
      </label>
      <button
        data-testid="e2e-submit"
        type="submit"
        disabled={pending}
        className="primary-button mt-4 w-full justify-center text-sm"
      >
        {pending ? "Signing in…" : "Sign in with E2E test account"}
      </button>
    </form>
  );
}