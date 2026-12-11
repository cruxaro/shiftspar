import assert from "node:assert/strict";
import { spawn, spawnSync } from "node:child_process";
import { randomBytes } from "node:crypto";
import { mkdtemp, mkdir, rm } from "node:fs/promises";
import { createServer } from "node:net";
import { tmpdir } from "node:os";
import path from "node:path";
import { chromium } from "playwright";

const root = await mkdtemp(path.join(tmpdir(), "shiftspar-browser-"));
const evidence = process.env.SHIFTSPAR_BROWSER_OUTPUT || path.resolve("artifacts/browser");
await mkdir(evidence, { recursive: true });
const bin = path.resolve(".venv/bin/shiftspar");
const db = path.join(root, "shift.sqlite");
const credentials = { SHIFTSPAR_ACCESS_TOKEN: randomBytes(32).toString("hex"),
  SHIFTSPAR_SESSION_KEY: randomBytes(32).toString("hex") };
const env = { ...process.env, ...credentials };
let server, browser;
try {
  const seeded = spawnSync(bin, ["--db", db, "demo"], { env, encoding: "utf8" });
  assert.equal(seeded.status, 0, seeded.stderr);
  const runs = JSON.parse(seeded.stdout);
  assert.deepEqual(runs.map((item) => item.total), [192, 164, 155]);
  const listener = createServer();
  await new Promise((resolve) => listener.listen(0, "127.0.0.1", resolve));
  const port = listener.address().port;
  await new Promise((resolve) => listener.close(resolve));
  const host = `http://127.0.0.1:${port}`;
  server = spawn(bin, ["--db", db, "serve", "--port", String(port)], { env, stdio: "ignore" });
  for (let i = 0; i < 50; i++) {
    try { if ((await fetch(`${host}/login`)).ok) break; }
    catch { if (i === 49) throw new Error("operator console did not start"); }
    await new Promise((resolve) => setTimeout(resolve, 100));
  }
  browser = await chromium.launch({ headless: true });
  const page = await browser.newPage({ bypassCSP: true, viewport: { width: 1400, height: 940 } });
  let checked = 0;
  const audit = async () => {
    await page.addScriptTag({ path: "node_modules/axe-core/axe.min.js" });
    const results = await page.evaluate(async () => (await axe.run({
      runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21aa"] },
    })).violations.map((item) => ({ id: item.id, nodes: item.nodes.map((node) => node.target) })));
    assert.deepEqual(results, []);
    checked++;
  };
  await page.goto(host);
  await page.getByLabel("Access token").fill(credentials.SHIFTSPAR_ACCESS_TOKEN);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByRole("heading", { name: "Packaging line" }).waitFor();
  await page.getByLabel("Replay minute").fill("44");
  await page.getByRole("button", { name: "Inspect minute" }).click();
  await page.getByText("FAULT", { exact: true }).waitFor();
  await audit();
  await page.screenshot({ path: path.join(evidence, "fault-replay.png"), fullPage: true });
  await page.getByRole("link", { name: "Press A" }).first().click();
  await page.getByLabel("Completion minute").fill("80");
  await page.getByLabel("Duration minutes").fill("2");
  await page.getByLabel("Notes").fill("Finished synthetic alignment check.");
  await page.getByRole("button", { name: "Record maintenance" }).click();
  await page.getByText("Finished synthetic alignment check.", { exact: true }).waitFor();
  await page.getByRole("link", { name: "Scenarios", exact: true }).click();
  await page.getByLabel("Scenario name").fill("Trial outage");
  await page.getByLabel("Outage asset").selectOption("press-a");
  await page.getByRole("button", { name: "Run quick scenario" }).click();
  await page.getByRole("heading", { name: "Trial outage" }).waitFor();
  await page.getByRole("button", { name: "Replay scenario" }).click();
  await page.getByRole("status").getByText("Scenario replay matched.").waitFor();
  await page.goto(`${host}/scenarios/${runs[2].scenario}`);
  await page.getByRole("heading", { name: "Maintenance schedule" }).waitFor();
  await audit();
  await page.screenshot({ path: path.join(evidence, "scenario.png"), fullPage: true });
  await page.goto(`${host}/compare?before=${runs[0].scenario}&after=${runs[2].scenario}`);
  await page.getByText("Change in completed units · -37", { exact: true }).waitFor();
  await page.setViewportSize({ width: 390, height: 844 });
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 390);
  await audit();
  await page.screenshot({ path: path.join(evidence, "compare-mobile.png"), fullPage: true });
  console.log(`Operator browser workflow and ${checked} axe views passed.`);
} finally {
  if (browser) await browser.close();
  if (server && server.exitCode === null) {
    const done = new Promise((resolve) => server.once("exit", resolve));
    server.kill();
    await done;
  }
  await rm(root, { recursive: true, force: true });
}
