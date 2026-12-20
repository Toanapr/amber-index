// Explicit, paid-quota browser evaluation. Never run by the offline Playwright suite.
import { mkdir, writeFile } from "node:fs/promises"
import { resolve } from "node:path"
import { setTimeout as delay } from "node:timers/promises"
import { chromium, type Page } from "@playwright/test"
import { assess, cases, repeats, type Case } from "./cases.ts"

const origin = "http://127.0.0.1:8000"

export async function ask(page: Page, item: Case) {
  const { question } = item
  await page.getByRole("textbox").fill(question)
  const start = performance.now()
  const endpoint = new URL("/api/chat", page.url()).href
  const [response] = await Promise.all([
    page.waitForResponse((res) => res.url() === endpoint && res.request().method() === "POST", {
      timeout: 80_000,
    }),
    page.getByRole("textbox").press("Enter"),
  ])
  const ms = Math.round(performance.now() - start)
  const status = response.status()
  if (status !== 200) return { status, ms, issues: ["HTTP " + status] }

  const { answer, sources } = await response.json()
  if (
    typeof answer !== "string" ||
    !Array.isArray(sources) ||
    !sources.every((s) => typeof s === "string") ||
    /fileSearchStores\/|AIza[\w-]{30,}/.test([answer, ...sources].join(" "))
  ) {
    return { status, ms, issues: ["Unsafe or invalid response omitted"] }
  }
  const article = page.getByRole("article")
  const visible = await article.locator(".answer").innerText({ timeout: 5_000 })
  const bullets = await article.getByRole("listitem").count()
  const links = await article
    .getByRole("link")
    .evaluateAll((links) => links.map((a) => a.getAttribute("href")))
  const issues = assess(item, visible, sources, bullets)
  if (JSON.stringify(links) !== JSON.stringify(sources))
    issues.push("Rendered links differ from API")
  if (JSON.stringify(response.request().postDataJSON()) !== JSON.stringify({ question })) {
    issues.push("Unexpected request body")
  }
  return { status, ms, answer, visible, bullets, sources, issues }
}

async function run() {
  const started = new Date().toISOString()
  const output = resolve(
    import.meta.dirname,
    "../../logs/chat-eval-" + started.replaceAll(":", "-"),
  )
  const browser = await chromium.launch()
  try {
    const page = await browser.newPage({ reducedMotion: "reduce" })
    await page.goto(origin)
    await page.getByRole("textbox").waitFor({ timeout: 5_000 })
    await mkdir(output, { recursive: true })
    console.log("Local report:", output)
    const rows = []
    const ids = [...cases.map((_, i) => i + 1), ...repeats]
    let nextStart = 0
    for (const [index, id] of ids.entries()) {
      const item = cases[id - 1]
      if (index) await page.reload()
      // Stay below the local limit of ten starts per address per minute.
      await delay(Math.max(0, nextStart - Date.now()))
      nextStart = Date.now() + 6_200
      const result = await ask(page, item).catch(() => ({
        status: null,
        ms: null,
        issues: ["Browser or response error"],
      }))
      const repeat = index >= cases.length
      rows.push({ id, repeat, question: item.question, ...result })
      console.log(
        repeat ? "Repeat" : "Question",
        id,
        result.ms,
        "ms",
        result.issues.join(", ") || "OK",
      )
      if (result.issues.length) process.exitCode = 1
      await writeFile(
        resolve(output, "results.json"),
        JSON.stringify({ started, rows }, null, 2) + "\n",
      )
    }
    const passed = rows.filter((row) => !row.issues.length)
    console.log("Passed screening:", passed.filter((row) => !row.repeat).length, "/", cases.length)
    console.log("Repeats:", passed.filter((row) => row.repeat).length, "/", repeats.length)
  } finally {
    await browser.close()
  }
}

if (import.meta.main) {
  run().catch(() => {
    console.error("Evaluation stopped. Check Chromium, the local server on port 8000 and logs/.")
    process.exitCode = 1
  })
}
