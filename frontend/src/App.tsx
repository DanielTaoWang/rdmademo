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
  const [documentId, setDocumentId] = useState<string>()
  const abort = useRef<AbortController | null>(null)
  const language: Language = 'zh'
  const document = documents.find((d) => d.id === documentId)

  useEffect(() => {
    fetchLanes().then(setLanes)
    fetchDocuments().then((docs) => {
      setDocuments(docs)
      setDocumentId((id) => id ?? docs[0]?.id)
    })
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

  function chooseDocument(id: string) {
    newConversation()
    setDocumentId(id)
  }

  const text = t(language)
  const presets = document?.questions.map((q) => q[language]) ?? []
  const presetButtons = (className: string) => (
    <div className={`presets ${className}`}>
      {presets.map((q) => (
        <button key={q} type="button" disabled={busy} onClick={() => ask(q)}>
          {q}
        </button>
      ))}
    </div>
  )

  return (
    <div className="app">
      <header className="topbar">
        <select value={documentId ?? ''} onChange={(e) => chooseDocument(e.target.value)} aria-label="document">
          {documents.map((d) => (
            <option key={d.id} value={d.id}>
              {d.title[language]}
            </option>
          ))}
        </select>
        <button type="button" onClick={newConversation}>
          {text.newConversation}
        </button>
      </header>
      <main className="lanes">
        {lanes.map((lane) => (
          <LaneColumn key={lane.id} lane={lane} turns={turns} language={language} />
        ))}
        {turns.length === 0 && presetButtons('center')}
      </main>
      {turns.length > 0 && presetButtons('compact')}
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
