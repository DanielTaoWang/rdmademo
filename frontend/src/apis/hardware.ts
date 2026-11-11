export interface Usage {
  used_gib: number
  total_gib: number
  usage: number | null
}

export interface HardwareReading {
  lane: string
  online: boolean
  gpu: { name?: string; used_gib: number; total_gib: number } | null
  cpu_usage?: number | null
  memory?: Usage
  ssd?: (Usage & { mount: string }) | null
}

export async function fetchHardware(): Promise<HardwareReading[]> {
  return (await fetch('/api/hardware')).json()
}
