import type { Ref } from 'react'
import type { LaneInfo } from '../../apis/lanes'
import type { Language } from '../../apis/types'
import type { Turn } from '../../turns'
import { AnswerCard } from '../AnswerCard'
import './index.css'

interface Props {
  turn: Turn
  lanes: LaneInfo[]
  language: Language
  ref?: Ref<HTMLDivElement>
}

/** One question in its own box, with every lane's answer side by side below it. */
export function ConversationTurn({ turn, lanes, language, ref }: Props) {
  return (
    <div className="turn" ref={ref}>
      <div className="question">{turn.question}</div>
      <div className="answers">
        {lanes.map((lane) => (
          <AnswerCard key={lane.id} lane={lane} answer={turn.answers[lane.id]} language={language} />
        ))}
      </div>
    </div>
  )
}
