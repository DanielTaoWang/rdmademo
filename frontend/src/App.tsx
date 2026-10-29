import { useEffect, useRef, useState } from 'react'
import { fetchDocuments, fetchLanes, streamChat, type DocumentInfo, type LaneInfo, type Language } from './api'
import { LaneColumn } from './LaneColumn'
import { t } from './i18n'
import { applyEvent, laneHistory, type Turn } from './turns'

export default function App() {
  const [lanes, setLanes] = useState<LaneInfo[]>([])
  const [documents, setDocuments] = useState<DocumentInfo[]>([])
  const [turns, setTurns] = useState<Turn[]>([])
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  const abort = useRef<AbortController | null>(null)
  const language: Language = 'zh'
  const document = documents[0]

  useEffect(() => {
    fetchLanes().then(setLanes)
    fetchDocuments().then(setDocuments)
  }, [])

  async function ask(question: string) {
    if (!document || busy || !question.trim()) return
    const history = Object.fromEntries(lanes.map((lane) => [lane.id, laneHistory(turns, lane.id)]))
    const controller = new AbortController()
    abort.current = controller
    setInput('')
    setBusy(true)
    setTurns((t) => [...t, { question, language, answers: {} }])
    try {
      await streamChat(
        { document_id: document.id, language, question, history },
        (event) => setTurns((t) => applyEvent(t, event)),
        controller.signal,
      )
    } catch (error) {
      if (!controller.signal.aborted) console.error(error)
    } finally {
      if (abort.current === controller) setBusy(false)
    }
  }

  function newConversation() {
    abort.current?.abort()
    abort.current = null
    setBusy(false)
    setTurns([])
  }

  const text = t(language)

  return (
    <div className="app">
      <header className="topbar">
        <button type="button" onClick={newConversation}>
          {text.newConversation}
        </button>
      </header>
      <main className="lanes">
        {lanes.map((lane) => (
          <LaneColumn key={lane.id} lane={lane} turns={turns} language={language} />
        ))}
      </main>
      <form
        className="composer"
        onSubmit={(e) => {
          e.preventDefault()
          ask(input)
        }}
      >
        <input value={input} onChange={(e) => setInput(e.target.value)} placeholder={text.placeholder} />
        <button type="submit" disabled={busy || !input.trim()}>
          {text.send}
        </button>
      </form>
    </div>
  )
}
