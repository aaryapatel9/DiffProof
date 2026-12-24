// Run with both local servers active. The optional live check uses provider credits.
import { chromium } from "playwright";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
const browser = await chromium.launch({
  channel: process.env.BROWSER_CHANNEL || "chrome",
});
try {
  const page = await browser.newPage({ colorScheme: "light" });
  const failures = [];
  page.on("pageerror", (e) => failures.push(e.message));
  const field = page.getByRole("textbox");
  const submit = page.getByRole("button", { name: "Analyze PR" });
  await page.goto("http://127.0.0.1:5173/");
  await page.getByText("Synthetic data").waitFor();
  await page.getByLabel("Switch to dark mode").click();
  await page.reload();
  await page.getByLabel("Switch to light mode").waitFor();
  assert.equal(
    await page
      .locator("html")
      .evaluate((el) => getComputedStyle(el).colorScheme),
    "dark",
  );
  await page.getByText("Synthetic data").waitFor();
  await field.fill("https://github.com/a/b/issues/1");
  await submit.click();
  await page.getByRole("alert").waitFor();
  await page.getByRole("button", { name: "How it works" }).click();
  await page.keyboard.press("Escape");
  await page.locator(".stat").first().click();
  assert.equal(await page.locator(".claim").count(), 2);
  await page.getByLabel("Filter by category").selectOption("TESTING");
  assert.equal(await page.locator(".claim").count(), 1);
  await page.getByLabel("Filter by category").selectOption("ALL");
  await page.getByLabel("Filter by verdict").selectOption("ALL");
  await page.locator(".claim summary").first().click();
  await page.locator("pre").first().waitFor();
  for (const width of [320, 360, 768, 1280]) {
    await page.setViewportSize({ width, height: 850 });
    assert.equal(
      await page.evaluate(() => document.documentElement.scrollWidth),
      width,
    );
  }
  await page.getByLabel("Switch to light mode").click();
  for (const format of ["Markdown", "JSON"]) {
    await page.locator(".exports summary").click();
    const downloaded = page.waitForEvent("download");
    await page.getByText(format, { exact: true }).click();
    const file = await downloaded;
    const text = await readFile(await file.path(), "utf8");
    assert.match(text, /C001/);
    assert.match(text, /E004/);
  }
  await page.getByLabel("Reanalyze").click();
  await page.getByText("Synthetic data").waitFor();
  console.log("Sample checks passed");
  if (process.argv.includes("--live")) {
    await field.fill("https://github.com/psf/requests/pull/7660");
    await submit.click();
    await page.waitForURL(/job=/);
    await page.reload();
    await page
      .locator(".results, [role=alert]")
      .first()
      .waitFor({ timeout: 190000 });
    if (await page.getByRole("alert").count())
      console.log(await page.getByRole("alert").first().innerText());
    assert.ok(await page.getByText("Verification report").count());
    console.log("Live claims:", await page.locator(".claim").count());
    await page.locator(".claim summary").first().click();
    await page.locator(".detail").first().waitFor();
  }
  assert.deepEqual(failures, []);
} finally {
  await browser.close();
}
