import { useEffect, useLayoutEffect, useRef, useState } from "react"
import { ArrowUpRight, BookOpen, Check, Copy, RotateCw } from "lucide-react"
import Markdown from "react-markdown"
import { Button } from "@/components/ui/button"
import { articleTitle, type Reply, type Turn } from "@/lib/chat"

function CopyReply({ reply }: { reply: Reply }) {
  const [label, setLabel] = useState("Copy answer")
  useEffect(() => {
    if (label === "Copy answer") return
    const timeout = setTimeout(() => setLabel("Copy answer"), 2500)
    return () => clearTimeout(timeout)
  }, [label])

  async function copy() {
    try {
      await navigator.clipboard.writeText([reply.answer, ...reply.sources].join("\n\n"))
      setLabel("Copied")
    } catch {
      setLabel("Select text to copy")
    }
  }
  return (
    <Button
      variant="ghost"
      size="sm"
      className="-ml-2 mt-3 text-xs text-muted-foreground"
      onClick={copy}
    >
      {label === "Copied" ? <Check /> : <Copy />}
      <span aria-live="polite">{label}</span>
    </Button>
  )
}

function Answer({ reply }: { reply: Reply }) {
  return (
    <>
      <div className="answer">
        <Markdown
          skipHtml
          unwrapDisallowed
          allowedElements={[
            "p",
            "ul",
            "ol",
            "li",
            "strong",
            "em",
            "code",
            "pre",
            "br",
            "blockquote",
          ]}
        >
          {reply.answer.replace(/^•(?=[ \t])/gm, "-")}
        </Markdown>
      </div>
      {reply.sources.length > 0 && (
        <section aria-label="Sources" className="mt-5 grid gap-2">
          <h3 className="text-[13px] font-semibold text-muted-foreground">Sources</h3>
          {reply.sources.map((url) => (
            <a key={url} href={url} target="_blank" rel="noopener noreferrer" className="source">
              <BookOpen className="size-[17px] shrink-0" />
              {articleTitle(url)}
              <ArrowUpRight className="size-4 shrink-0" />
            </a>
          ))}
        </section>
      )}
      <CopyReply reply={reply} />
    </>
  )
}

type Props = { turns: Turn[]; onRetry: () => void }

export function Conversation({ turns, onRetry }: Props) {
  const latest = useRef<HTMLElement>(null)
  useLayoutEffect(() => {
    latest.current?.scrollIntoView({ block: "start" })
  }, [turns])
  return (
    <main aria-label="Conversation" className="min-h-0 flex-1 overflow-y-auto">
      <h1 className="sr-only">Chat with OptiBot</h1>
      <div className="frame chat-log mx-auto" role="log" aria-relevant="additions text">
        {turns.map(({ question, outcome }, index) => (
          <article key={index} ref={index === turns.length - 1 ? latest : null}>
            <p className="question">{question}</p>
            <div className="flex items-start gap-3">
              <img
                src="/mark.svg"
                width="34"
                height="34"
                alt=""
                className="mt-[-6px] hidden sm:block"
              />
              <div className="min-w-0 flex-1">
                <h2 className="mb-2 flex items-center gap-1.5 font-bold tracking-tight">
                  <img src="/mark.svg" width="28" height="28" alt="" className="sm:hidden" />{" "}
                  OptiBot
                </h2>
                {outcome.state === "searching" && (
                  <p
                    className="searching flex items-center gap-2 text-muted-foreground"
                    role="status"
                  >
                    Searching the Help Center
                    <span aria-hidden="true">
                      <i />
                      <i />
                      <i />
                    </span>
                  </p>
                )}
                {outcome.state === "answered" && <Answer reply={outcome.reply} />}
                {outcome.state === "failed" && (
                  <div role="alert">
                    <p>{outcome.message}</p>
                    {index === turns.length - 1 && (
                      <Button variant="outline" className="mt-3 rounded-full" onClick={onRetry}>
                        <RotateCw /> Retry
                      </Button>
                    )}
                  </div>
                )}
              </div>
            </div>
          </article>
        ))}
      </div>
    </main>
  )
}
