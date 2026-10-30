import { useEffect, useRef, useState } from 'react'
import { fetchDocuments, fetchLanes, streamChat, type DocumentInfo, type LaneInfo, type Language } from './api'
import { AnswerCard } from './AnswerCard'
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
  const latestTurn = useRef<HTMLDivElement>(null)
  const [language, setLanguage] = useState<Language>('zh')
  const document = documents.find((d) => d.id === documentId)
  const ready = document?.status === 'ready'

  useEffect(() => {
    fetchLanes().then(setLanes)
  }, [])

  // Poll until every document has finished warming up.
  const warming = documents.length === 0 || documents.some((d) => d.status === 'warming')
  useEffect(() => {
    if (!warming) return
    const load = () =>
      fetchDocuments().then((docs) => {
        setDocuments(docs)
        setDocumentId((id) => id ?? docs.find((d) => d.status === 'ready')?.id)
      })
    load()
    const timer = setInterval(load, 1000)
    return () => clearInterval(timer)
  }, [warming])

  // Bring each new question into view; its answers then stream below it.
  useEffect(() => {
    latestTurn.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }, [turns.length])

  async function ask(question: string) {
    if (!document || !ready || busy || !question.trim()) return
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
        <button key={q} type="button" className="control" disabled={busy || !ready} onClick={() => ask(q)}>
          {q}
        </button>
      ))}
    </div>
  )

  return (
    <div className="app">
      <header className="topbar">
        <span className="brand">RDMA KV Cache Demo</span>
        <select className="control" value={documentId ?? ''} onChange={(e) => chooseDocument(e.target.value)} aria-label="document">
          {documents.map((d) => (
            <option key={d.id} value={d.id} disabled={d.status !== 'ready'}>
              {d.title[language]}
              {d.status === 'warming' && ` (${text.warming})`}
              {d.status === 'failed' && ` (${text.failed})`}
            </option>
          ))}
        </select>
        <button type="button" className="control" onClick={newConversation}>
          {text.newConversation}
        </button>
        <span className="spacer" />
        <div className="lang-switch" role="group" aria-label="language">
          {(['zh', 'en'] as const).map((lang) => (
            <button key={lang} type="button" className="control" aria-pressed={language === lang} onClick={() => setLanguage(lang)}>
              {lang === 'zh' ? '中文' : 'English'}
            </button>
          ))}
        </div>
      </header>
      <main className="thread">
        {turns.length === 0 && presetButtons('center')}
        {turns.map((turn, i) => (
          <div className="turn" key={i} ref={i === turns.length - 1 ? latestTurn : undefined}>
            <div className="question">{turn.question}</div>
            <div className="answers">
              {lanes.map((lane) => (
                <AnswerCard key={lane.id} lane={lane} answer={turn.answers[lane.id]} language={language} />
              ))}
            </div>
          </div>
        ))}
      </main>
      <footer className="footer">
        {turns.length > 0 && presetButtons('compact')}
        <form
          className="composer"
          onSubmit={(e) => {
            e.preventDefault()
            ask(input)
          }}
        >
          <input value={input} onChange={(e) => setInput(e.target.value)} placeholder={text.placeholder} />
          <button type="submit" className="send" disabled={busy || !ready || !input.trim()}>
            {text.send}
          </button>
        </form>
      </footer>
    </div>
  )
}
