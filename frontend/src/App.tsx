import { useEffect, useRef, useState } from 'react'
import { streamChat } from './apis/chat'
import { fetchDocuments, type DocumentInfo } from './apis/documents'
import { fetchLanes, type LaneInfo } from './apis/lanes'
import type { Language } from './apis/types'
import { Composer } from './components/Composer'
import { ConversationTurn } from './components/ConversationTurn'
import { HardwarePanel } from './components/HardwarePanel'
import { PresetQuestions } from './components/PresetQuestions'
import { TopBar } from './components/TopBar'
import { applyEvent, type Turn } from './turns'
import './App.css'

export default function App() {
  const [lanes, setLanes] = useState<LaneInfo[]>([])
  const [documents, setDocuments] = useState<DocumentInfo[]>([])
  const [turns, setTurns] = useState<Turn[]>([])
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

  // Poll until every document is ready: a failed warmup is retried by the backend.
  const warming = documents.length === 0 || documents.some((d) => d.status !== 'ready')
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
    const controller = new AbortController()
    abort.current = controller
    setBusy(true)
    setTurns((t) => [...t, { question, answers: {} }])
    try {
      await streamChat(
        // Every question stands alone: past turns are shown but never sent back.
        { document_id: document.id, question, history: {} },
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

  const presets = document?.questions.map((q) => q[language]) ?? []
  const canAsk = ready && !busy

  return (
    <div className="app">
      <TopBar
        documents={documents}
        documentId={documentId}
        onChooseDocument={chooseDocument}
        onNewConversation={newConversation}
        language={language}
        onChooseLanguage={setLanguage}
      />
      <HardwarePanel lanes={lanes} cacheSizeGb={document?.cache_size_gb} language={language} />
      <main className="thread">
        {turns.length === 0 && <PresetQuestions questions={presets} disabled={!canAsk} onAsk={ask} variant="center" />}
        {turns.map((turn, i) => (
          <ConversationTurn
            key={i}
            ref={i === turns.length - 1 ? latestTurn : undefined}
            turn={turn}
            lanes={lanes}
            language={language}
          />
        ))}
      </main>
      <footer className="footer">
        {turns.length > 0 && <PresetQuestions questions={presets} disabled={!canAsk} onAsk={ask} variant="compact" />}
        <Composer language={language} disabled={!canAsk} onAsk={ask} />
      </footer>
    </div>
  )
}
