import { expect, test, type Page } from "@playwright/test";

// The public demo must work with NO session: a visitor lands on /en/demo,
// asks a question, and gets a grounded answer with citations from the
// synthetic handbook seeded by scripts/e2e_seed.py.

async function askDemo(page: Page, question: string): Promise<void> {
  // The composer is only usable once the demo collections have loaded;
  // wait for that fetch so the first question is never sent with an empty
  // collection scope.
  await page.waitForResponse(
    (response) => response.url().includes("/api/demo/v1/collections") && response.ok(),
    { timeout: 15_000 },
  );
  const composer = page.getByLabel("Ask a question about the sample handbook…");
  await expect(composer).toBeVisible();
  await composer.fill(question);
  await composer.press("Enter");
}

test("a public visitor can ask the live demo without signing in", async ({ page }) => {
  await page.goto("/en/demo");
  await expect(page.getByText("Live demo", { exact: true }).first()).toBeVisible();
  await expect(page.getByText("Synthetic sample data · this conversation is not saved")).toBeVisible();

  await askDemo(page, "How many days of paid leave do employees get?");

  // MOCK_LLM answers from the retrieved leave chunk with real citations.
  await expect(page.getByText(/20 days of paid leave/)).toBeVisible({ timeout: 30_000 });
  await expect(page.getByText(/leave-policy\.pdf/).first()).toBeVisible();
});

test("the login page offers the demo when it is enabled", async ({ page }) => {
  await page.goto("/en/login");
  await expect(page.getByRole("link", { name: /Try the live demo/ })).toBeVisible();
});

test("the demo proxy refuses write and admin paths", async ({ page }) => {
  await page.goto("/en/demo");
  const create = await page.request.post("/api/demo/v1/collections", {
    headers: { origin: process.env.E2E_BASE_URL ?? "http://localhost:3000" },
    data: { name: "should-never-exist" },
  });
  expect(create.status()).toBe(404);
  const admin = await page.request.get("/api/demo/v1/admin/status");
  expect(admin.status()).toBe(404);
});
