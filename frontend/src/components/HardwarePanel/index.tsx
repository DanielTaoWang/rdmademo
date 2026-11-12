import { useEffect, useState } from 'react'
import { fetchHardware, type HardwareReading } from '../../apis/hardware'
import type { LaneInfo } from '../../apis/lanes'
import type { Language } from '../../apis/types'
import { t } from '../../i18n'
import './index.css'

interface Props {
  lanes: LaneInfo[]
  /** The chosen document's KV cache size, shown on the lanes that cache it. */
  cacheSizeGb?: number | null
  language: Language
}

/** Each lane machine's GPU, CPU, memory and cache SSD, refreshed every second. */
export function HardwarePanel({ lanes, cacheSizeGb, language }: Props) {
  const [readings, setReadings] = useState<HardwareReading[]>([])
  const text = t(language)

  useEffect(() => {
    const load = () => fetchHardware().then(setReadings, () => setReadings([]))
    load()
    const timer = setInterval(load, 1000)
    return () => clearInterval(timer)
  }, [])

  if (readings.length === 0) return null
  return (
    <section className="hardware" aria-label="hardware">
      {lanes.map((lane) => {
        const reading = readings.find((r) => r.lane === lane.id)
        if (!reading) return <div key={lane.id} />
        return (
          <div key={lane.id} className="hardware-card" data-lane={lane.id} data-role={lane.role}>
            <span className="hardware-title">
              {lane.title[language]}
              {lane.role === 'cached' && cacheSizeGb != null && ` (${text.cacheSize}: ${cacheSizeGb} GB)`}
            </span>
            {reading.gpu && (
              <Meter
                metric="gpu"
                label="GPU"
                value={gib(reading.gpu)}
                percent={(reading.gpu.used_gib / reading.gpu.total_gib) * 100}
                detail={reading.gpu.name}
              />
            )}
            {reading.online ? (
              <>
                <Meter
                  metric="cpu"
                  label="CPU"
                  value={reading.cpu_usage == null ? '—' : `${reading.cpu_usage.toFixed(1)}%`}
                  percent={reading.cpu_usage}
                />
                {reading.memory && (
                  <Meter metric="memory" label={text.memory} value={gib(reading.memory)} percent={reading.memory.usage} />
                )}
                {reading.ssd && (
                  <Meter
                    metric="ssd"
                    label="SSD"
                    value={gib(reading.ssd)}
                    percent={reading.ssd.usage}
                    detail={reading.ssd.mount}
                  />
                )}
              </>
            ) : (
              <span className="hardware-offline">{text.monitorOffline}</span>
            )}
          </div>
        )
      })}
    </section>
  )
}

function gib({ used_gib, total_gib }: { used_gib: number; total_gib: number }) {
  return `${used_gib.toFixed(1)} / ${total_gib.toFixed(1)} GiB`
}

interface MeterProps {
  metric: string
  label: string
  value: string
  percent: number | null | undefined
  detail?: string
}

function Meter({ metric, label, value, percent, detail }: MeterProps) {
  return (
    <div className="meter" data-metric={metric} title={detail}>
      <div className="meter-text">
        <span className="meter-label">{label}</span>
        <span className="meter-value">{value}</span>
      </div>
      <div className="meter-bar">
        <div className="meter-fill" style={{ width: `${Math.min(percent ?? 0, 100)}%` }} />
      </div>
      {/* Always present, so every meter's bar sits on the same line. */}
      <span className="meter-detail">{detail}</span>
    </div>
  )
}
