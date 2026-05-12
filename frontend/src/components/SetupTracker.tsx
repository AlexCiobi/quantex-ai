import clsx from 'clsx'
import type { SetupState } from '../types'

const STATES: Array<{ key: SetupState; label: string }> = [
  { key: 'WAITING_FOR_SWEEP', label: 'Watching for Sweep' },
  { key: 'SWEEP_DETECTED',    label: 'Sweep Detected' },
  { key: 'MSS_CONFIRMED',     label: 'MSS Confirmed' },
  { key: 'BOS_CONFIRMED',     label: 'BOS Confirmed' },
  { key: 'WAITING_FOR_ENTRY', label: 'Waiting for Entry' },
  { key: 'SIGNAL_ACTIVE',     label: 'Signal Active' },
]

const STATE_ORDER = STATES.map(s => s.key)

interface SetupTrackerProps {
  state: SetupState
}

export default function SetupTracker({ state }: SetupTrackerProps) {
  const currentIdx = STATE_ORDER.indexOf(state)

  return (
    <div className="bg-surface rounded-xl border border-border p-3">
      <div className="text-[10px] text-text-muted font-medium uppercase tracking-[0.1em] mb-3">Setup Progress</div>
      <div className="space-y-0">
        {STATES.map((s, idx) => {
          const done = idx < currentIdx
          const active = idx === currentIdx
          const isLast = idx === STATES.length - 1

          return (
            <div key={s.key} className="flex items-start gap-3">
              {/* Dot + connecting line */}
              <div className="flex flex-col items-center">
                <div className={clsx(
                  'rounded-full shrink-0',
                  done   ? 'w-[6px] h-[6px] bg-accent/40' :
                  active ? 'w-[8px] h-[8px] bg-accent ring-[3px] ring-accent/20' :
                           'w-[6px] h-[6px] bg-[rgba(255,255,255,0.15)]'
                )} />
                {!isLast && (
                  <div className="w-px h-5 border-l border-dashed border-[rgba(255,255,255,0.08)]" />
                )}
              </div>
              <span className={clsx(
                'text-[11px] -mt-0.5',
                done   ? 'text-text-muted line-through' :
                active ? 'text-text-primary font-medium' :
                         'text-text-muted'
              )}>
                {s.label}
              </span>
            </div>
          )
        })}
      </div>
    </div>
  )
}
