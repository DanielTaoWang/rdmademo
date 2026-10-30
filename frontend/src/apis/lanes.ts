import type { Localized } from './types'

export interface LaneInfo {
  id: string
  role: 'cached' | 'uncached'
  title: Localized
}

export async function fetchLanes(): Promise<LaneInfo[]> {
  return (await fetch('/api/lanes')).json()
}
