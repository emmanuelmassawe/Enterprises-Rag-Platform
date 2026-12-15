import createNextIntlPlugin from "next-intl/plugin";

const withNextIntl = createNextIntlPlugin("./src/i18n/request.ts");

export default withNextIntl({
  // Vercel packages the app with its own adapter; `standalone` is only needed
  // by the self-hosted image (web/Dockerfile copies .next/standalone).
  output: process.env.VERCEL ? undefined : "standalone",
  poweredByHeader: false,
  reactStrictMode: true,
});
