const assert = require("node:assert/strict");
const { chromium } = require("playwright");
(async () => {
  const browser = await chromium.launch({
    headless: true,
    args: process.env.CIVIC_NO_SANDBOX ? ["--no-sandbox"] : [],
  });
  try {
    const page = await browser.newPage({
      viewport: { width: 1440, height: 1000 },
      reducedMotion: "reduce",
    });
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    await page.goto(process.env.CIVIC_URL || "http://127.0.0.1:8012/");
    await page.waitForSelector(".signal-card");
    await page.locator("#window").selectOption("30");
    assert.match(
      await page.locator("#metrics").innerText(),
      /30 eligible days/,
    );
    await page.locator("#toggle-table").click();
    assert.equal(await page.locator("#daily-table tbody tr").count(), 30);
    const download = page.waitForEvent("download");
    await page.locator("#export").click();
    assert.equal(
      (await download).suggestedFilename(),
      "civic-signal-daily.csv",
    );
    await page.locator("#window").selectOption("90");
    await page.locator(".signal-card").first().click();
    await page.locator("#write-brief").waitFor({ timeout: 90000 });
    assert.equal(await page.locator(".evidence-grid table").count(), 2);
    assert.ok((await page.locator(".evidence-grid tbody tr").count()) > 0);
    await page
      .getByRole("link", { name: "How it works", exact: false })
      .click();
    await page.locator("#method").waitFor({ state: "visible" });
    for (const width of [390, 768, 1024]) {
      await page.setViewportSize({ width, height: 844 });
      await page.getByRole("link", { name: "Overview", exact: false }).click();
      assert.equal(
        await page.evaluate(
          () => document.documentElement.scrollWidth > innerWidth,
        ),
        false,
        `Overflow at ${width}px`,
      );
    }
    assert.deepEqual(errors, []);
    console.log(
      "Browser checks passed: navigation, comparisons, CSV export, mobile layout and console.",
    );
  } finally {
    await browser.close();
  }
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
