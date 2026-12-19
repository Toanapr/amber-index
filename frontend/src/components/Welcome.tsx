import { ArrowUpRight, CalendarDays, CloudSun } from "lucide-react"
import { Composer } from "@/components/Composer"

const questions = [
  {
    text: "How do I add a YouTube video?",
    icon: (
      <svg viewBox="0 0 24 24" aria-hidden="true" className="size-6">
        <rect y="4" width="24" height="16" rx="5" fill="#f92338" />
        <path d="M10 8.5v7l6-3.5Z" fill="white" />
      </svg>
    ),
    color: "bg-rose-50 dark:bg-rose-400/15",
  },
  {
    text: "How do I show a weather forecast?",
    icon: <CloudSun className="size-6 text-amber-500" />,
    color: "bg-amber-50 dark:bg-amber-400/15",
  },
  {
    text: "How do I display my Google Calendar?",
    icon: <CalendarDays className="size-[22px] text-blue-500" />,
    color: "bg-blue-50 dark:bg-blue-400/15",
  },
]

function Mascot() {
  return (
    <div className="mascot relative mx-auto" aria-hidden="true">
      <img src="/optibot.webp" width="512" height="507" alt="" fetchPriority="high" />
      <svg className="absolute inset-0 size-full overflow-visible" viewBox="0 0 160 160">
        <defs>
          <path id="glint" d="M0-12Q1-1 10 0Q1 1 0 12Q-1 1-10 0Q-1-1 0-12" />
        </defs>
        <use href="#glint" transform="translate(-13 47) rotate(-8)" fill="#5a96ff" />
        <use href="#glint" transform="translate(-27 66) scale(.48)" fill="#89b7ff" />
        <use href="#glint" transform="translate(175 92) rotate(8) scale(.82)" fill="#ffbc46" />
        <use href="#glint" transform="translate(159 26) scale(.5)" fill="#74abff" />
      </svg>
    </div>
  )
}

export function Welcome({ onSend }: { onSend: (question: string) => void }) {
  return (
    <main className="welcome frame mx-auto my-auto">
      <div className="text-center">
        <Mascot />
        <h1>How can I help you today?</h1>
        <p className="intro text-muted-foreground">
          Get step-by-step answers from the OptiSigns Help Center.
        </p>
      </div>
      <Composer onSend={onSend} busy={false} />
      <section aria-label="Suggested questions" className="suggestions grid sm:grid-cols-3">
        {questions.map(({ text, icon, color }) => (
          <button className="suggestion group" key={text} onClick={() => onSend(text)}>
            <span className={"grid size-10 shrink-0 place-items-center rounded-xl " + color}>
              {icon}
            </span>
            <span className="suggestion-text">{text}</span>
            <ArrowUpRight className="suggestion-arrow size-[18px] shrink-0 transition-colors group-hover:text-primary" />
          </button>
        ))}
      </section>
    </main>
  )
}
