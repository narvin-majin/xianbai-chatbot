import { expect, test } from "@playwright/test";

const OWNER_USER = "narvin";
const OWNER_PASS = "PlaywrightPass123!";

/**
 * Ensures the test instance is signed in (runs one-time owner setup on fresh DB,
 * or signs in cleanly on subsequent tests in the same Playwright run).
 */
async function ensureSignedIn(page: import("@playwright/test").Page) {
  await page.goto("/");

  const setupHeading = page.getByRole("heading", { name: "Create owner account" });
  const signInHeading = page.getByRole("heading", { name: "Sign in to AI Chat" });
  const appHeading = page.getByRole("heading", { name: "AI Chat" });

  await Promise.race([
    setupHeading.waitFor({ state: "visible" }),
    signInHeading.waitFor({ state: "visible" }),
    appHeading.waitFor({ state: "visible" }),
  ]);

  if (await setupHeading.isVisible()) {
    await page.getByLabel("Username").fill(OWNER_USER);
    await page.getByLabel("Password", { exact: true }).fill(OWNER_PASS);
    await page.getByLabel("Confirm password").fill(OWNER_PASS);
    await page.getByRole("button", { name: "Create owner account" }).click();
  } else if (await signInHeading.isVisible()) {
    await page.getByLabel("Username").fill(OWNER_USER);
    await page.getByLabel("Password", { exact: true }).fill(OWNER_PASS);
    await page.getByRole("button", { name: "Sign in" }).click();
  }

  await expect(appHeading).toBeVisible();
}

test.describe("Personal AI Chatbot V1.0 E2E (Offline MockProvider)", () => {
  test("protects API endpoints when unauthenticated and supports owner setup/login", async ({
    page,
    request,
    isMobile,
  }) => {
    test.skip(isMobile, "Owner setup & API 401 gate verified once on desktop project");

    // Unauthenticated API access must return 401
    const unauth = await request.get("/api/conversations");
    expect(unauth.status()).toBe(401);

    await ensureSignedIn(page);

    // Reload preserves authenticated session via HttpOnly cookie
    await page.reload();
    await expect(page.getByRole("heading", { name: "AI Chat" })).toBeVisible();

    // Sign out returns to Sign-in screen (setup permanently locked)
    await page.getByRole("button", { name: "Open settings" }).click();
    await page.getByRole("button", { name: "Sign out" }).click();
    await expect(page.getByRole("heading", { name: "Sign in to AI Chat" })).toBeVisible();
  });

  test("streams multi-turn chat, persists manual model selection, and supports Stop", async ({
    page,
    isMobile,
  }) => {
    test.skip(isMobile, "Desktop streaming flow");
    await ensureSignedIn(page);

    // Manually switch model to Gemini Pro
    const trigger = page.getByTestId("model-selector-trigger");
    await trigger.click();
    await page.getByRole("option", { name: /Gemini Pro/i }).click();
    await expect(trigger).toHaveText(/Gemini Pro/);

    // Reload verifies selected model persisted in SQLite settings
    await page.reload();
    await expect(page.getByTestId("model-selector-trigger")).toHaveText(/Gemini Pro/);

    // Start new chat and stream a response
    await page.getByRole("button", { name: "New chat" }).click();
    const input = page.getByRole("textbox", { name: "Message input" });
    await input.fill("Summarise my DBMS notes and create a Markdown file.");
    await page.getByRole("button", { name: "Send message" }).click();

    // Expect streaming assistant response & downloadable DBMS_notes.md artifact card
    await expect(page.getByTestId("artifact-card").first()).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText("DBMS_notes.md").first()).toBeVisible();

    // Preview artifact modal safely
    await page.getByText("DBMS_notes.md").first().click();
    await expect(page.getByRole("dialog", { name: "Preview DBMS_notes.md" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Download", exact: true })).toBeVisible();
    await page.getByRole("button", { name: "Close preview" }).click();

    // Verify Stop button cancels an active stream cleanly
    await input.fill("Write a long explanation about Docker networking and security basics.");
    await page.getByRole("button", { name: "Send message" }).click();
    const stopBtn = page.getByRole("button", { name: "Stop generating" });
    await expect(stopBtn).toBeVisible({ timeout: 5_000 });
    await stopBtn.click();
    await expect(page.getByRole("button", { name: "Send message" })).toBeVisible();
  });

  test("uploads valid text file, rejects unsupported extension, and opens usage/settings modals", async ({
    page,
    isMobile,
  }) => {
    test.skip(isMobile, "Desktop upload & modal flow");
    await ensureSignedIn(page);

    await page.getByRole("button", { name: "New chat" }).click();
    const fileInput = page.getByTestId("file-upload-input");

    // Unsupported extension rejected client-side with clear notice
    await fileInput.setInputFiles({
      name: "script.exe",
      mimeType: "application/octet-stream",
      buffer: Buffer.from("MZbad"),
    });
    await expect(page.getByRole("status")).toContainText("not supported");

    // Valid TXT file uploads cleanly via POST /api/files/upload
    await fileInput.setInputFiles({
      name: "study_notes.txt",
      mimeType: "text/plain",
      buffer: Buffer.from("ACID: Atomicity, Consistency, Isolation, Durability."),
    });
    await expect(page.getByText("study_notes.txt")).toBeVisible({ timeout: 10_000 });

    // Settings modal contains General, Appearance (Dark Mode), and API Usage tabs
    await page.getByRole("button", { name: "Open settings" }).click();
    const settingsDialog = page.getByRole("dialog", { name: "Settings" });
    await expect(settingsDialog).toBeVisible();
    await expect(settingsDialog).toContainText("Disabled by policy");

    await settingsDialog.getByRole("tab", { name: "Appearance" }).click();
    await settingsDialog.getByTestId("theme-option-dark").click();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");

    await settingsDialog.getByRole("tab", { name: "API Usage" }).click();
    await expect(settingsDialog).toContainText("Free Tier");
    await page.getByRole("button", { name: "Close settings" }).click();

    // Dark theme persists across reload without reverting to light
    await page.reload();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");

    // Incognito toggle activates private session state and disables file uploads
    const incognitoBtn = page.getByTestId("incognito-toggle");
    await incognitoBtn.click();
    await expect(incognitoBtn).toHaveAttribute("aria-pressed", "true");
    await expect(page.getByRole("heading", { name: "Incognito chat" })).toBeVisible();
    await expect(page.getByRole("button", { name: /File uploads disabled in Incognito/i })).toBeDisabled();
    await expect(page.getByRole("button", { name: /Live Voice is disabled in Incognito/i })).toBeDisabled();
  });

  test("adapts cleanly to iPhone Safari viewport (390x844) with drawer sidebar and collapsible footer", async ({
    page,
    isMobile,
  }) => {
    test.skip(!isMobile, "Mobile viewport check runs only on mobile-iphone project");
    await ensureSignedIn(page);

    // Starts cleanly on a blank New chat screen with no pre-attached files
    await expect(page.getByRole("heading", { name: "How can I help today?" })).toBeVisible();
    await expect(page.getByText("Unit_1.pdf")).toBeHidden();

    // Sidebar drawer AND desktop collapsed icon rail are both hidden on narrow phone screens
    const sidebar = page.getByRole("complementary", { name: "Chat history" });
    await expect(sidebar).toBeHidden();
    const collapsedRail = page.getByRole("navigation", { name: "Collapsed sidebar shortcuts" });
    await expect(collapsedRail).toBeHidden();

    // Zero horizontal overflow on iPhone Safari 390x844 viewport
    const overflowInfo = await page.evaluate(() => ({
      scrollWidth: document.documentElement.scrollWidth,
      innerWidth: window.innerWidth,
    }));
    expect(overflowInfo.scrollWidth).toBeLessThanOrEqual(overflowInfo.innerWidth);

    // Toggle opens mobile drawer overlay, Close button dismisses it cleanly
    await page.getByRole("button", { name: "Show sidebar" }).click();
    await expect(sidebar).toBeVisible();
    await page.getByRole("button", { name: "Close sidebar" }).click();
    await expect(sidebar).toBeHidden();

    // Usage footer stats start collapsed on mobile and expand on chevron click
    const statsRow = page.getByTestId("usage-stats-row");
    await expect(statsRow).toBeHidden();
    await page.getByRole("button", { name: "Expand usage details" }).click();
    await expect(statsRow).toBeVisible();
    await page.getByRole("button", { name: "Collapse usage details" }).click();
    await expect(statsRow).toBeHidden();

    // Confirm zero overflow remains even after opening DBMS revision with Markdown content
    await page.getByRole("button", { name: "Show sidebar" }).click();
    await page.getByText("DBMS revision").click();
    await expect(page.getByText("DBMS_notes.md")).toBeVisible();
    const afterOpenOverflow = await page.evaluate(() => ({
      scrollWidth: document.documentElement.scrollWidth,
      innerWidth: window.innerWidth,
    }));
    expect(afterOpenOverflow.scrollWidth).toBeLessThanOrEqual(afterOpenOverflow.innerWidth);
  });
});
