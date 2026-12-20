export type Reply = { answer: string; sources: string[] }
export type Outcome =
  | { state: "searching" }
  | { state: "answered"; reply: Reply }
  | { state: "failed"; message: string }

export type Turn = { question: string; outcome: Outcome }

const guide = /^https:\/\/support\.optisigns\.com\/hc\/en-us\/articles\/\d+(?:-[^\s/?#\\]+)?$/

export function articleTitle(url: string) {
  const slug = url.slice(url.lastIndexOf("/") + 1).replace(/^\d+-?/, "")
  try {
    return decodeURIComponent(slug).replaceAll("-", " ") || "OptiSigns help article"
  } catch {
    return "OptiSigns help article"
  }
}

export async function ask(question: string): Promise<Outcome> {
  try {
    const response = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question }),
      signal: AbortSignal.timeout(75_000),
      redirect: "error",
    })
    if (!response.ok) {
      if (response.status === 429 && Number(response.headers.get("Retry-After")) > 60) {
        return { state: "failed", message: "This demo has reached its daily limit. Try again later." }
      }
      const message =
        response.status === 429
          ? "OptiBot is busy. Please try again in a minute."
          : "I couldn’t reach the Help Center. Please try again."
      return { state: "failed", message }
    }
    const { answer, sources } = await response.json()
    if (typeof answer !== "string" || !answer.trim() || !Array.isArray(sources)) {
      throw new Error("Invalid reply")
    }
    const verified = sources.filter(
      (url): url is string => typeof url === "string" && guide.test(url),
    )
    return { state: "answered", reply: { answer, sources: [...new Set(verified)].slice(0, 3) } }
  } catch (error) {
    const message =
      error instanceof DOMException && error.name === "TimeoutError"
        ? "The search took too long. Please try again."
        : "I couldn’t connect to OptiBot. Check your connection and try again."
    return { state: "failed", message }
  }
}
