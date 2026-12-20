import { test, expect } from "@playwright/test"

const question = "How do I add a YouTube video?"
const guide =
  "https://support.optisigns.com/hc/en-us/articles/360051014713-How-to-Use-YouTube-with-OptiSigns"
const answer = {
  answer:
    "* Open **Files/Assets** and choose **Apps**.\n* Select **YouTube**, paste the URL and click **Save**.",
  sources: [guide],
}

test.beforeEach(async ({ page, context, baseURL }) => {
  // The test server also disables Vite's API proxy, even when local Gemini is running.
  await context.route("**/*", (route) =>
    route
      .request()
      .url()
      .startsWith(baseURL + "/")
      ? route.continue()
      : route.abort(),
  )
  await page.goto("/")
})

test("a suggestion sends one question, shows progress and opens a verified guide", async ({
  page,
  context,
}) => {
  const calls: unknown[] = []
  const { promise, resolve } = Promise.withResolvers<void>()
  await page.route("**/api/chat", async (route) => {
    expect(route.request().method()).toBe("POST")
    calls.push(route.request().postDataJSON())
    await promise
    await route.fulfill({ json: answer })
  })
  await page.getByRole("button", { name: question }).click()
  await expect(page.getByRole("status")).toContainText("Searching")
  await expect(page.getByRole("button", { name: "Send question" })).toBeDisabled()
  await page.getByRole("textbox").fill("Next question")
  await page.getByRole("textbox").press("Enter")
  resolve()
  await expect(page.getByRole("listitem")).toHaveCount(2)
  await expect(page.locator("strong").first()).toHaveText("Files/Assets")
  expect(calls).toEqual([{ question }])
  await expect(page.getByRole("textbox")).toHaveValue("Next question")
  const source = page.getByRole("link", { name: "How to Use YouTube with OptiSigns" })
  await expect(source).toHaveAttribute("href", guide)
  await context.route(guide, (route) =>
    route.fulfill({ contentType: "text/html", body: "<title>Guide</title>" }),
  )
  const opened = page.waitForEvent("popup")
  await source.click()
  await expect(await opened).toHaveTitle("Guide")
  await context.grantPermissions(["clipboard-read", "clipboard-write"])
  await page.getByRole("button", { name: "Copy answer" }).click()
  await expect(page.getByRole("button", { name: "Copied" })).toBeVisible()
  expect(await page.evaluate(() => navigator.clipboard.readText())).toContain(guide)
})

test("the daily cap does not suggest a one-minute retry", async ({ page }) => {
  await page.route("**/api/chat", (route) =>
    route.fulfill({ status: 429, headers: { "Retry-After": "3600" } }),
  )
  await page.getByRole("button", { name: question }).click()
  await expect(page.getByRole("alert")).toContainText("daily limit")
})

test("retry repeats the original input once without duplicating a turn", async ({ page }) => {
  const calls: unknown[] = []
  await page.route("**/api/chat", (route) => {
    calls.push(route.request().postDataJSON())
    return calls.length === 1
      ? route.fulfill({ status: 503, json: { detail: "private upstream error" } })
      : route.fulfill({ json: answer })
  })
  const input = page.getByRole("textbox")
  await input.fill("   ")
  await expect(page.getByRole("button", { name: "Send question" })).toBeDisabled()
  await input.fill("  Can I use YouTube?")
  await input.press("Shift+Enter")
  await input.pressSequentially("Show me.  ")
  await input.press("Enter")
  await expect(page.getByRole("alert")).not.toContainText("private")
  await page.getByRole("button", { name: "Retry" }).click()
  await expect(page.getByRole("region", { name: "Sources" })).toBeVisible()
  await expect(page.getByRole("article")).toHaveCount(1)
  expect(calls).toEqual(Array(2).fill({ question: "Can I use YouTube?\nShow me." }))
})

test("a refusal has no sources and previous chats live only until reload", async ({ page }) => {
  const refusal = "I couldn’t find an answer in the help articles."
  await page.route("**/api/chat", (route) =>
    route.fulfill({ json: { answer: refusal, sources: [] } }),
  )
  await page.getByRole("textbox").fill("How do I bake bread?")
  await page.getByRole("button", { name: "Send question" }).click()
  await expect(page.getByText(refusal)).toBeVisible()
  await expect(page.getByRole("article").getByRole("link")).toHaveCount(0)
  await page.getByRole("button", { name: "New chat" }).click()
  await page.getByRole("button", { name: "Chat history" }).click()
  await page.getByRole("dialog").getByText("How do I bake bread?").click()
  await expect(page.getByText(refusal)).toBeVisible()
  await page.reload()
  await page.getByRole("button", { name: "Chat history" }).click()
  await expect(page.getByRole("dialog")).toContainText("No conversations yet.")
})

test("model markup cannot add links or images and untrusted source URLs are dropped", async ({
  page,
}) => {
  await page.route("**/api/chat", (route) =>
    route.fulfill({
      json: {
        answer:
          "[Untrusted](https://example.org/) ![image](https://example.org/test.png) <img src='/x'>",
        sources: [
          guide,
          guide,
          "https://support.optisigns.com.example.org/hc/en-us/articles/1",
          "javascript:void(0)",
        ],
      },
    }),
  )
  await page.getByRole("button", { name: question }).click()
  const article = page.getByRole("article")
  await expect(article.getByRole("link")).toHaveCount(1)
  await expect(article.getByRole("link")).toHaveAttribute("href", guide)
  await expect(article.locator(".answer img, .answer a")).toHaveCount(0)
})

test("a background reply stays with its own conversation", async ({ page }) => {
  const { promise, resolve } = Promise.withResolvers<void>()
  await page.route("**/api/chat", async (route) => {
    if (route.request().postDataJSON().question === question) {
      await promise
      await route.fulfill({ json: answer })
    } else {
      await route.fulfill({ json: { answer: "Choose Weather Wall.", sources: [] } })
    }
  })
  await page.getByRole("button", { name: question }).click()
  await page.getByRole("button", { name: "New chat" }).click()
  await page.getByRole("button", { name: /weather forecast/ }).click()
  await expect(page.getByText("Choose Weather Wall.")).toBeVisible()
  resolve()
  await page.getByRole("button", { name: "Chat history" }).click()
  await page.getByRole("dialog").getByText(question).click()
  await expect(page.getByRole("region", { name: "Sources" })).toBeVisible()
  await expect(page.getByText("Choose Weather Wall.")).toHaveCount(0)
})

test("a narrow viewport fits long messages, history and the composer", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 568 })
  await page.getByRole("button", { name: "Switch to dark mode" }).click()
  await expect(page.locator("html")).toHaveClass("dark")
  await page.route("**/api/chat", (route) =>
    route.fulfill({ json: { ...answer, answer: "x".repeat(600) } }),
  )
  const checkWidth = async () =>
    expect(await page.evaluate(() => document.body.scrollWidth)).toBe(320)
  await checkWidth()
  await page.getByRole("textbox").fill("y".repeat(900))
  await page.getByRole("button", { name: "Send question" }).click()
  const link = page.getByRole("article").getByRole("link")
  await link.scrollIntoViewIfNeeded()
  await expect(link).toBeInViewport()
  await expect(page.getByRole("textbox")).toBeInViewport()
  await checkWidth()
  await page.getByRole("button", { name: "Chat history" }).click()
  await expect(page.getByRole("dialog")).toBeInViewport()
  await checkWidth()
})

test("keyboard users can recover from a network failure and rate limiting", async ({ page }) => {
  let attempt = 0
  await page.route("**/api/chat", (route) => {
    attempt += 1
    if (attempt === 1) return route.abort()
    if (attempt === 2) return route.fulfill({ status: 429 })
    return route.fulfill({ json: answer })
  })
  await page.getByRole("textbox").focus()
  await page.keyboard.type(question)
  await page.keyboard.press("Enter")
  await expect(page.getByRole("alert")).toContainText("connection")
  const retry = page.getByRole("button", { name: "Retry" })
  await retry.press("Enter")
  await expect(page.getByRole("alert")).toContainText("in a minute")
  await retry.press("Enter")
  await expect(page.getByRole("article").getByRole("link")).toHaveAttribute("href", guide)
  await page.getByRole("button", { name: "Chat history" }).press("Enter")
  await expect(page.getByRole("dialog")).toBeVisible()
  await page.keyboard.press("Escape")
  await expect(page.getByRole("button", { name: "Chat history" })).toBeFocused()
  expect(attempt).toBe(3)
})
