import { notFound } from "next/navigation";
import { DemoWorkspace } from "@/components/workspace/demo-workspace";
import { routing } from "@/i18n/routing";
import { hasLocale } from "next-intl";

export const dynamic = "force-dynamic";

export async function generateMetadata({ params }: { params: Promise<{ locale: string }> }) {
  const { locale } = await params;
  return { title: locale === "sw" ? "Onyesho la moja kwa moja" : "Live demo" };
}

export default async function DemoPage({ params }: { params: Promise<{ locale: string }> }) {
  const { locale } = await params;
  if (!hasLocale(routing.locales, locale)) notFound();
  if (process.env.DEMO_ENABLED !== "true") notFound();
  return <DemoWorkspace locale={locale} />;
}
