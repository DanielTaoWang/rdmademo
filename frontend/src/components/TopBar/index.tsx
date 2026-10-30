import type { DocumentInfo } from '../../apis/documents'
import type { Language } from '../../apis/types'
import { t } from '../../i18n'
import './index.css'

interface Props {
  documents: DocumentInfo[]
  documentId: string | undefined
  onChooseDocument: (id: string) => void
  onNewConversation: () => void
  language: Language
  onChooseLanguage: (language: Language) => void
}

export function TopBar({ documents, documentId, onChooseDocument, onNewConversation, language, onChooseLanguage }: Props) {
  const text = t(language)
  return (
    <header className="topbar">
      <span className="brand">RDMA KV Cache Demo</span>
      <select
        className="control"
        value={documentId ?? ''}
        onChange={(e) => onChooseDocument(e.target.value)}
        aria-label="document"
      >
        {documents.map((d) => (
          <option key={d.id} value={d.id} disabled={d.status !== 'ready'}>
            {d.title[language]}
            {d.status === 'warming' && ` (${text.warming})`}
            {d.status === 'failed' && ` (${text.failed})`}
          </option>
        ))}
      </select>
      <button type="button" className="control" onClick={onNewConversation}>
        {text.newConversation}
      </button>
      <span className="spacer" />
      <div className="lang-switch" role="group" aria-label="language">
        {(['zh', 'en'] as const).map((lang) => (
          <button
            key={lang}
            type="button"
            className="control"
            aria-pressed={language === lang}
            onClick={() => onChooseLanguage(lang)}
          >
            {lang === 'zh' ? '中文' : 'English'}
          </button>
        ))}
      </div>
    </header>
  )
}
