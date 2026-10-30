import type { Language } from './types'

export interface HistoryTurn {
  question: string
  language: Language
  answer: string
}

export interface ChatRequest {
  document_id: string
  language: Language
  question: string
  history: Record<string, HistoryTurn[]>
}

export type LaneEvent =
  | { lane: string; type: 'content' | 'reasoning'; text: string }
  | { lane: string; type: 'ttft'; seconds: number }
  | { lane: string; type: 'done' }
  | { lane: string; type: 'error'; code: string; message: string }

export async function streamChat(body: ChatRequest, onEvent: (e: LaneEvent) => void, signal: AbortSignal) {
  const response = await fetch('/api/chat', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    signal,
  })
  if (!response.ok || !response.body) throw new Error(`chat failed: ${response.status}`)
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader()
  let buffer = ''
  for (;;) {
    const { value, done } = await reader.read()
    if (done) return
    buffer += value
    const frames = buffer.split('\n\n')
    buffer = frames.pop() ?? ''
    for (const frame of frames) {
      if (frame.startsWith('data:')) onEvent(JSON.parse(frame.slice(5)))
    }
  }
}
