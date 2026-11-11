import { useEffect, useRef } from 'react'
import Markdown from 'react-markdown'
import type { LaneInfo } from '../../apis/lanes'
import type { Language } from '../../apis/types'
import { t } from '../../i18n'
import type { LaneAnswer } from '../../turns'
import { Loading } from '../Loading'
import './index.css'

interface Props {
  lane: LaneInfo
  answer: LaneAnswer | undefined
  language: Language
}

/** One lane's answer to one question, in a fixed-height box that scrolls on its own. */
export function AnswerCard({ lane, answer, language }: Props) {
  const text = t(language)
  const body = useRef<HTMLDivElement>(null)
  // Follow the stream unless the viewer has scrolled up to read.
  const following = useRef(true)

  useEffect(() => {
    const el = body.current
    if (el && following.current) el.scrollTop = el.scrollHeight
  }, [answer?.content, answer?.reasoning, answer?.error])

  return (
    <section className="answer-card" data-lane={lane.id} data-role={lane.role}>
      <header className="lane-header">
        <span className="lane-title">{lane.title[language]}</span>
        {answer?.ttft !== undefined && <span className="ttft">{text.ttft(answer.ttft)}</span>}
      </header>
      <div
        className="answer-body"
        ref={body}
        onScroll={(e) => {
          const el = e.currentTarget
          following.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40
        }}
      >
        {answer?.reasoning && (
          <details className="reasoning">
            <summary>{text.reasoning}</summary>
            <p>{answer.reasoning}</p>
          </details>
        )}
        {answer?.content ? (
          <div className="content">
            <Markdown>{answer.content}</Markdown>
          </div>
        ) : (
          !answer?.done && <Loading />
        )}
        {answer?.error && (
          <div className="error">
            {errorText(answer.error, text)}
          </div>
        )}
      </div>
    </section>
  )
}

function errorText(error: { code: string; message: string }, text: ReturnType<typeof t>) {
  if (error.code === 'unreachable') return text.unreachable
  if (error.code === 'not_warmed') return text.notWarmed
  if (error.code === 'context_length') return text.contextLength
  return `${text.laneError}${error.message}`
}
