import Markdown from 'react-markdown'
import type { LaneInfo, Language } from './api'
import { t } from './i18n'
import type { Turn } from './turns'

interface Props {
  lane: LaneInfo
  turns: Turn[]
  language: Language
}

export function LaneColumn({ lane, turns, language }: Props) {
  const text = t(language)
  return (
    <section className="lane" data-lane={lane.id} data-role={lane.role}>
      <header className="lane-title">{lane.title[language]}</header>
      <div className="lane-body">
        {turns.map((turn, i) => {
          const answer = turn.answers[lane.id]
          return (
            <div className="turn" key={i}>
              <div className="question">{turn.question}</div>
              <div className="answer">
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
                {answer?.done && answer.ttft !== undefined && <div className="ttft">{text.ttft(answer.ttft)}</div>}
                {answer?.error && (
                  <div className="error">
                    {answer.error.code === 'context_length'
                      ? text.contextLength
                      : `${text.laneError}${answer.error.message}`}
                  </div>
                )}
              </div>
            </div>
          )
        })}
      </div>
    </section>
  )
}

function Loading() {
  return (
    <div className="loading" aria-label="loading">
      <span />
      <span />
      <span />
    </div>
  )
}
