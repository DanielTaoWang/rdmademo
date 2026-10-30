import './index.css'

interface Props {
  questions: string[]
  disabled: boolean
  onAsk: (question: string) => void
  /** Large and centred over the empty thread, or a compact row once the conversation starts. */
  variant: 'center' | 'compact'
}

export function PresetQuestions({ questions, disabled, onAsk, variant }: Props) {
  return (
    <div className={`presets ${variant}`}>
      {questions.map((q) => (
        <button key={q} type="button" className="control" disabled={disabled} onClick={() => onAsk(q)}>
          {q}
        </button>
      ))}
    </div>
  )
}
