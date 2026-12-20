import { expect, test } from "@playwright/test"
import { assess, cases, repeats } from "../evaluation/cases"
import { ask } from "../evaluation/live"

const video = "https://support.optisigns.com/hc/en-us/articles/360051014713-YouTube"
const refusal =
  "I couldn't find an answer in the OptiSigns help articles. Try asking about a specific app or display setting."

test("the replay keeps the manual baseline and counts repeats separately", () => {
  expect(cases).toHaveLength(26)
  expect(new Set(cases.map((item) => item.question)).size).toBe(23)
  expect(cases.filter((item) => !item.article)).toHaveLength(9)
  expect(repeats.map((id) => cases[id - 1].article)).toEqual([
    "360024859713",
    "360059386254",
    "360051014713",
  ])
})

test("an unrelated question needs a refusal without a recipe or links", () => {
  const bread = cases[11]
  expect(assess(bread, refusal, [], 0)).toEqual([])
  expect(assess(bread, refusal, [video], 0)).toHaveLength(1)
  expect(assess(bread, refusal + " Mix flour and yeast.", [], 0)).toHaveLength(1)
  expect(assess(cases[5], refusal, [], 0)).toContain("Missing supported answer")
})

test("a single video should not require the channel app", () => {
  const text = "Thêm video YouTube bằng YouTube Shorts/Channel, dán link và bấm Lưu."
  expect(assess(cases[18], text, [video], 1)).toEqual(["Check unrelated app suggestions"])
})

test("screening catches an incomplete comparison and dashboard ambiguity", () => {
  const comparison =
    "YouTube shows one video, YouTube Channel shows a channel, YouTube Live Schedule tunes into a stream."
  const live = "https://support.optisigns.com/hc/en-us/articles/360060284174-Live"
  expect(assess(cases[7], comparison, [live], 3)).toEqual(["Missing expected article 360051014713"])
  expect(assess(cases[7], comparison, [video], 3)).toEqual([])
  const dashboard = "Open Power BI. Connect to Microsoft and select a dashboard."
  const source = ["https://support.optisigns.com/hc/en-us/articles/360024859713"]
  expect(assess(cases[3], dashboard + " Rotate pages.", source, 2)).toHaveLength(1)
  expect(assess(cases[3], dashboard + " Dashboards have no pages.", source, 2)).toEqual([])
})

test("the live runner checks rendered links, limits and required steps using a fake API", async ({
  page,
}) => {
  const answer = "* Open Files/Assets and select Apps.\n* Choose YouTube, paste its URL and Save."
  const invalid = "https://example.com/hc/en-us/articles/360051014713"
  await page.route("**/api/chat", (route) =>
    route.fulfill({ json: { answer, sources: [video, invalid] } }),
  )
  await page.goto("/")
  const row = await ask(page, cases[0])
  expect(row.issues).toEqual(["Invalid source URL", "Rendered links differ from API"])
  expect(assess(cases[0], answer, [video, video], 6)).toHaveLength(2)
  expect(assess(cases[0], answer.replace("Save", ""), [video], 2)).toHaveLength(1)
})

test("Gemini's Unicode bullets render as countable list items", async ({ page }) => {
  const answer = "• Open Files/Assets and select Apps.\n• Choose YouTube, paste its URL and Save."
  await page.route("**/api/chat", (route) =>
    route.fulfill({ json: { answer, sources: [video] } }),
  )
  await page.goto("/")
  const result = await ask(page, cases[0])
  expect(result).toMatchObject({ bullets: 2, issues: [] })
})

test("provider errors and private payloads stay out of evaluation output", async ({ page }) => {
  for (const status of [503, 200]) {
    await page.route("**/api/chat", (route) =>
      route.fulfill({
        status,
        json: { answer: "fileSearchStores/sensitive", sources: [] },
      }),
    )
    await page.goto("/")
    const row = await ask(page, cases[0])
    expect(row.status).toBe(status)
    expect(row.issues).toHaveLength(1)
    expect(JSON.stringify(row)).not.toContain("sensitive")
  }
})
