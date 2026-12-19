import { useEffect, useState } from "react"
import { ArrowUpRight, BookOpen, History, MessageSquare, Moon, Plus, Sun } from "lucide-react"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog"
import type { Turn } from "@/lib/chat"

type Props = {
  chats: Turn[][]
  selected: number | null
  onSelect: (id: number | null) => void
}

export function Header({ chats, selected, onSelect }: Props) {
  const [dark, setDark] = useState(false)
  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark)
  }, [dark])
  const themeLabel = dark ? "Switch to light mode" : "Switch to dark mode"
  return (
    <header className="topbar flex shrink-0 items-center justify-between">
      <div className="flex items-center gap-2">
        <img width="38" height="38" src="/mark.svg" alt="" />
        <span className="text-[23px] font-bold tracking-[-0.045em]">OptiBot</span>
      </div>
      <nav aria-label="Chat controls" className="flex items-center gap-1 sm:gap-2">
        {selected !== null && (
          <Button variant="outline" className="rounded-full" onClick={() => onSelect(null)}>
            <Plus className="size-[18px]" /> New chat
          </Button>
        )}
        <Dialog>
          <DialogTrigger asChild>
            <Button variant="ghost" className="rounded-full" aria-label="Chat history">
              <History className="size-[18px]" />
              <span className="hidden sm:inline">History</span>
            </Button>
          </DialogTrigger>
          <DialogContent className="rounded-3xl">
            <DialogHeader>
              <DialogTitle className="text-xl">Chat history</DialogTitle>
              <DialogDescription>
                Chats stay in this tab until you reload or close it.
              </DialogDescription>
            </DialogHeader>
            {chats.length === 0 ? (
              <p className="rounded-xl bg-accent px-5 py-8 text-center text-sm">
                No conversations yet.
              </p>
            ) : (
              <div className="grid max-h-[55dvh] min-w-0 gap-1 overflow-auto">
                {chats
                  .map(([first], index) => (
                    <DialogClose key={index} asChild>
                      <button
                        className="flex min-w-0 items-center gap-3 rounded-xl p-3 text-left text-sm hover:bg-accent aria-current:bg-accent"
                        aria-current={index === selected}
                        onClick={() => onSelect(index)}
                      >
                        <MessageSquare className="size-4 shrink-0 text-primary" />
                        <span className="truncate">{first.question}</span>
                      </button>
                    </DialogClose>
                  ))
                  .reverse()}
              </div>
            )}
          </DialogContent>
        </Dialog>
        <Button variant="ghost" asChild className="rounded-full">
          <a
            href="https://support.optisigns.com/"
            target="_blank"
            rel="noopener noreferrer"
            aria-label="Help Center"
          >
            <span className="hidden sm:inline">Help Center</span>
            <ArrowUpRight className="hidden size-[18px] sm:inline" />
            <BookOpen className="size-[18px] sm:hidden" />
          </a>
        </Button>
        <span className="mx-1 h-5 w-px bg-border sm:mx-2" aria-hidden="true" />
        <Button
          variant="ghost"
          size="icon"
          className="rounded-full"
          onClick={() => setDark(!dark)}
          aria-label={themeLabel}
          title={themeLabel}
        >
          {dark ? <Sun className="size-[19px]" /> : <Moon className="size-[19px]" />}
        </Button>
      </nav>
    </header>
  )
}
