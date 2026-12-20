import { useState } from "react"
import { Composer } from "@/components/Composer"
import { Conversation } from "@/components/Conversation"
import { Header } from "@/components/Header"
import { Welcome } from "@/components/Welcome"
import { ask, type Turn } from "@/lib/chat"

export function App() {
  const [chats, setChats] = useState<Turn[][]>([])
  const [selected, setSelected] = useState<number | null>(null)
  const turns = selected === null ? [] : chats[selected]
  const last = turns.at(-1)
  const busy = last?.outcome.state === "searching"

  async function send(question: string, retry = false) {
    if (busy) return
    const id = selected ?? chats.length
    const previous = retry ? turns.slice(0, -1) : turns
    function update(turn: Turn) {
      setChats((current) => {
        const next = [...current]
        next[id] = [...previous, turn]
        return next
      })
    }
    setSelected(id)
    update({ question, outcome: { state: "searching" } })
    update({ question, outcome: await ask(question) })
  }

  return (
    <div className={selected === null ? "app landing" : "app thread"}>
      <Header chats={chats} selected={selected} onSelect={setSelected} />
      {last ? (
        <>
          <Conversation turns={turns} onRetry={() => send(last.question, true)} />
          <div className="frame mx-auto pt-3">
            <Composer key={selected} onSend={send} busy={busy} />
          </div>
        </>
      ) : (
        <Welcome onSend={send} />
      )}
      <footer>Independent demo. Questions go to Gemini. Keep personal details private.</footer>
    </div>
  )
}
