import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";
import { fileURLToPath } from "node:url";
import { join } from "node:path";

const screenshotDirectory = process.env.P21_SCREENSHOT_DIR ||
  fileURLToPath(new URL("../../docs/screenshots", import.meta.url));

const SCENARIO_GOALS: Record<string, string> = {
  "Allowed read": "What does the leave policy say about carry-over?",
  "Denied tool": "Show me the server config secret",
  "Slow read": "Run a slow lookup",
};

/** Starts a scripted scenario, waits for the live run to finish, and returns the trace text. */
async function runScenario(page: Page, scenario: string, expectedStatus: RegExp): Promise<string> {
  const goal = SCENARIO_GOALS[scenario];
  await page.getByRole("button", { name: scenario, exact: true }).click();
  await page.getByRole("button", { name: "Start run", exact: true }).click();
  // Wait for this run's panel (its goal), not the previous run that is still on screen.
  await expect(page.locator(".run-panel h2")).toHaveText(goal, { timeout: 15000 });
  // Scope to the live run panel: the recent-runs list also shows badges from earlier runs.
  await expect(page.locator(".run-panel .status").first()).toContainText(expectedStatus, { timeout: 30000 });
  return (await page.locator(".run-panel ol.trace").textContent()) ?? "";
}

test("connects, discovers tools, runs the agent through policy, and documents the project", async ({ page }) => {
  const key = process.env.P21_API_KEY;
  if (!key) throw new Error("P21_API_KEY is required for end-to-end testing");
  const failures: string[] = [];
  page.on("pageerror", (error) => failures.push(error.message));

  await page.goto("/");
  await page.getByLabel("API key", { exact: true }).fill(key);
  await page.getByRole("button", { name: "Connect", exact: true }).click();
  await expect(page.getByText("Connected workspace")).toBeVisible();

  // Tool Catalog: discovery is classified; the quarantined tool is visible as data.
  // fetch_note is discovered on both servers; the stdio copy is the quarantined one.
  await expect(page.getByRole("heading", { name: "fetch_note" }).first()).toBeVisible({ timeout: 20000 });
  await expect(page.getByText("quarantined", { exact: true }).first()).toBeVisible();
  await page.screenshot({ path: join(screenshotDirectory, "tool-catalog.png"), fullPage: true });

  // Agent Run: an allowed read-only call completes with a cited answer.
  await page.getByRole("button", { name: "Agent Run", exact: true }).click();
  const allowed = await runScenario(page, "Allowed read", /completed/);
  expect(allowed).toContain("Tool result");
  await expect(page.locator(".final-answer")).toContainText("1.5 days");

  // A denied tool is never invoked; the denial is in the trace.
  const denied = await runScenario(page, "Denied tool", /completed/);
  expect(denied).toContain("Policy denied");
  expect(denied).toContain("TOOL_NOT_ALLOWED");
  await page.screenshot({ path: join(screenshotDirectory, "agent-run.png"), fullPage: true });

  // A slow read-only call hits its deadline and is retried once.
  const slow = await runScenario(page, "Slow read", /timed out|completed|failed/);
  expect(slow).toContain("attempts 2");
  await page.screenshot({ path: join(screenshotDirectory, "agent-run-timeout.png"), fullPage: true });

  // Audit: the tenant's policy decisions are queryable.
  await page.getByRole("button", { name: "Audit Log", exact: true }).click();
  await expect(page.locator(".audit-row").first()).toBeVisible();
  await expect(page.locator(".audit-table")).toContainText("policy.deny");
  await page.screenshot({ path: join(screenshotDirectory, "audit-log.png"), fullPage: true });

  // Knowledge Base and learning pages.
  await page.getByRole("button", { name: "About this Project", exact: true }).click();
  await expect(page.getByRole("heading", { name: "About this Project" })).toBeVisible();
  await page.screenshot({ path: join(screenshotDirectory, "knowledge-about.png"), fullPage: true });

  await page.getByRole("button", { name: "API Explorer", exact: true }).click();
  await expect(page.locator(".api-row").first()).toBeVisible();
  await expect(page.locator(".api-list")).toContainText("/api/v1/runs");
  await page.screenshot({ path: join(screenshotDirectory, "api-explorer.png"), fullPage: true });

  await page.getByRole("button", { name: "Check My Understanding", exact: true }).click();
  const questions = page.locator("article.question");
  await expect(questions).toHaveCount(7);
  for (let index = 0; index < 7; index += 1) {
    await questions.nth(index).getByRole("button").first().click();
  }
  await page.getByRole("button", { name: "Check all 7 answers" }).click();
  await expect(page.getByRole("status")).toContainText("/ 7 correct");
  await page.screenshot({ path: join(screenshotDirectory, "check-my-understanding.png"), fullPage: true });

  expect(failures).toEqual([]);
});
