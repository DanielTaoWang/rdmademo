import type { Localized } from './types'

export interface DocumentInfo {
  id: string
  title: Localized
  questions: Localized[]
  cache_size_gb: number | null
  status: 'warming' | 'ready' | 'failed'
}

export async function fetchDocuments(): Promise<DocumentInfo[]> {
  return (await fetch('/api/documents')).json()
}
