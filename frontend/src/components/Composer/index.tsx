import { useState } from 'react'
import type { Language } from '../../apis/types'
import { t } from '../../i18n'
import './index.css'

interface Props {
  language: Language
  disabled: boolean
  onAsk: (question: string) => void
}

export function Composer({ language, disabled, onAsk }: Props) {
  const text = t(language)
  const [input, setInput] = useState('')
  const canSend = !disabled && input.trim() !== ''

  return (
    <form
      className="composer"
      onSubmit={(e) => {
        e.preventDefault()
        if (!canSend) return
        onAsk(input)
        setInput('')
      }}
    >
      <input value={input} onChange={(e) => setInput(e.target.value)} placeholder={text.placeholder} />
      <button type="submit" className="send" disabled={!canSend}>
        {text.send}
      </button>
    </form>
  )
}
