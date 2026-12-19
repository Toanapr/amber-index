import { useState } from "react"
import { ArrowUp, LoaderCircle } from "lucide-react"
import { Button } from "@/components/ui/button"

type Props = { busy: boolean; onSend: (question: string) => void }

export function Composer({ busy, onSend }: Props) {
  const [draft, setDraft] = useState("")
  const question = draft.trim()
  return (
    <form
      aria-label="Ask OptiBot"
      className="composer flex items-end gap-3"
      onSubmit={(event) => {
        event.preventDefault()
        if (question && !busy) {
          onSend(question)
          setDraft("")
        }
      }}
    >
      <textarea
        value={draft}
        aria-label="Ask a question about OptiSigns"
        placeholder="Ask about OptiSigns…"
        rows={1}
        maxLength={1000}
        enterKeyHint="send"
        onChange={(event) => setDraft(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
            event.preventDefault()
            event.currentTarget.form?.requestSubmit()
          }
        }}
        className="min-w-0 flex-1 resize-none self-center bg-transparent outline-none"
      />
      <Button
        type="submit"
        aria-label="Send question"
        disabled={!question || busy}
        size="icon"
        className="send size-11 rounded-full text-white disabled:opacity-100 sm:size-12"
      >
        {busy ? (
          <LoaderCircle className="size-5 animate-spin" />
        ) : (
          <ArrowUp className="size-6" strokeWidth={2.25} />
        )}
      </Button>
    </form>
  )
}
