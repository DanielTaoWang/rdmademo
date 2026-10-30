import type { Localized } from './types'

export interface DocumentInfo {
  id: string
  title: Localized
  questions: Localized[]
  status: 'warming' | 'ready' | 'failed'
}

export async function fetchDocuments(): Promise<DocumentInfo[]> {
  return (await fetch('/api/documents')).json()
}
