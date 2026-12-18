import { readFileSync } from "node:fs";
import path from "node:path";
import { expect, test, type Page } from "@playwright/test";

const ORIGIN = process.env.E2E_BASE_URL ?? "http://localhost:3000";
const FIXTURE = path.join(__dirname, "fixtures", "leave-policy.pdf");
const COMPOSER = "Ask a question about your knowledge base…";

async function login(page: Page): Promise<void> {
  await page.goto("/en/login");
  await page.getByTestId("e2e-email").fill("admin@e2e.test");
  await page.getByTestId("e2e-submit").click();
  // Lands on the workspace root ("/en" or the unprefixed "/"), never login.
  await expect(page).toHaveURL(/\/(en)?\/?$/);
  await expect(page.getByPlaceholder(COMPOSER)).toBeVisible();
}

test("signs in through the E2E credentials provider", async ({ page }) => {
  await login(page);
  await expect(page.getByRole("button", { name: /Answer from:/ })).toBeVisible();
});

test("ingests a PDF and answers from it with citations", async ({ page }) => {
  await login(page);

  // Setup runs through the same authenticated Next.js proxy the UI uses.
  const collectionRes = await page.request.post("/api/rag/v1/collections", {
    headers: { origin: ORIGIN },
    data: { name: `E2E Handbook ${Date.now()}` },
  });
  expect(collectionRes.ok()).toBeTruthy();
  const collection = (await collectionRes.json()) as { id: string; name: string };

  const uploadRes = await page.request.post("/api/rag/v1/documents", {
    headers: {
      origin: ORIGIN,
      "Idempotency-Key": crypto.randomUUID().replaceAll("-", "") + crypto.randomUUID().replaceAll("-", ""),
    },
    multipart: {
      file: {
        name: "leave-policy.pdf",
        mimeType: "application/pdf",
        buffer: readFileSync(FIXTURE),
      },
      collection_id: collection.id,
    },
  });
  expect(uploadRes.ok()).toBeTruthy();
  const { document } = (await uploadRes.json()) as { document: { id: string } };

  await expect
    .poll(
      async () => {
        const res = await page.request.get(`/api/rag/v1/documents/${document.id}`);
        const body = (await res.json()) as { status: string };
        return body.status;
      },
      { timeout: 60_000 },
    )
    .toBe("ready");

  await page.goto("/en");
  await page.getByRole("button", { name: /Answer from:/ }).click();
  await page.getByRole("checkbox", { name: collection.name }).check();
  await page.getByRole("button", { name: "Done" }).click();

  await page.getByPlaceholder(COMPOSER).fill("What is the leave policy?");
  await page.getByRole("button", { name: "Send question" }).click();

  await expect(page.getByText("20 days of paid leave")).toBeVisible({ timeout: 45_000 });
  await expect(page.getByRole("button", { name: "Helpful answer" })).toBeVisible();
});