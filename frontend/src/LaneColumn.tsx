import type { LaneInfo, Language } from './api'
import type { Turn } from './turns'

interface Props {
  lane: LaneInfo
  turns: Turn[]
  language: Language
}

export function LaneColumn({ lane, turns, language }: Props) {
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
                {answer?.content ? <div className="content">{answer.content}</div> : !answer?.done && <Loading />}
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
