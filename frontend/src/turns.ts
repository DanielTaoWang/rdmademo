import type { HistoryTurn, LaneEvent } from './apis/chat'
import type { Language } from './apis/types'

export interface LaneAnswer {
  content: string
  reasoning: string
  ttft?: number
  error?: { code: string; message: string }
  done: boolean
}

/** One question, sent to every lane at once, with each lane's own answer. */
export interface Turn {
  question: string
  language: Language
  answers: Record<string, LaneAnswer>
}

const empty: LaneAnswer = { content: '', reasoning: '', done: false }

export function applyEvent(turns: Turn[], event: LaneEvent): Turn[] {
  const last = turns[turns.length - 1]
  if (!last) return turns
  const answer = { ...(last.answers[event.lane] ?? empty) }
  switch (event.type) {
    case 'content':
      answer.content += event.text
      break
    case 'reasoning':
      answer.reasoning += event.text
      break
    case 'ttft':
      answer.ttft = event.seconds
      break
    case 'done':
      answer.done = true
      break
    case 'error':
      answer.error = { code: event.code, message: event.message }
      answer.done = true
      break
  }
  return [...turns.slice(0, -1), { ...last, answers: { ...last.answers, [event.lane]: answer } }]
}

/** The past turns a lane sends back: only its own, completed, successful answers. */
export function laneHistory(turns: Turn[], laneId: string): HistoryTurn[] {
  return turns.flatMap((turn) => {
    const answer = turn.answers[laneId]
    if (!answer?.done || answer.error) return []
    return [{ question: turn.question, language: turn.language, answer: answer.content }]
  })
}
