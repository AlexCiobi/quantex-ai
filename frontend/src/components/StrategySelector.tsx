import clsx from 'clsx'
import { useAppStore } from '../store/appStore'
import { STRATEGY_META, ALL_STRATEGIES } from '../types'
import type { StrategyOrAll, Strategy } from '../types'

interface Props {
  context?: 'live' | 'backtest' | 'settings'
  showAll?: boolean
  badges?: Partial<Record<StrategyOrAll, string | number>>
  onChange?: (s: StrategyOrAll) => void
  compact?: boolean
  className?: string
}

interface TabDef {
  id: StrategyOrAll
  label: string
  shortLabel: string
  color: string
  activeColor: string
}

const ALL_TAB: TabDef = {
  id: 'ALL',
  label: 'All Strategies',
  shortLabel: 'All',
  color: '#4B5563',
  activeColor: '#8B92A5',
}

const INACTIVE_STYLE: React.CSSProperties = {
  background: '#1A1D24',
  border: '1px solid rgba(255,255,255,0.2)',
  borderRadius: '8px',
  color: '#8B92A5',
  padding: '6px 16px',
  fontSize: '13px',
  fontWeight: 500,
  cursor: 'pointer',
  display: 'flex',
  alignItems: 'center',
  gap: '6px',
  whiteSpace: 'nowrap',
  transition: 'border-color 150ms ease, color 150ms ease',
}

const ACTIVE_STYLE: React.CSSProperties = {
  background: 'rgba(0,200,150,0.15)',
  border: '1px solid #00C896',
  borderRadius: '8px',
  color: '#00C896',
  padding: '6px 16px',
  fontSize: '13px',
  fontWeight: 600,
  cursor: 'pointer',
  display: 'flex',
  alignItems: 'center',
  gap: '6px',
  whiteSpace: 'nowrap',
  transition: 'border-color 150ms ease, color 150ms ease',
}

export default function StrategySelector({
  context = 'live',
  showAll = false,
  badges,
  onChange,
  compact = false,
  className,
}: Props) {
  const { selectedStrategy, setSelectedStrategy } = useAppStore()

  const tabs: TabDef[] = [
    ...(showAll ? [ALL_TAB] : []),
    ...ALL_STRATEGIES.map((s: Strategy) => ({
      id: s as StrategyOrAll,
      label: STRATEGY_META[s].label,
      shortLabel: STRATEGY_META[s].shortLabel,
      color: STRATEGY_META[s].color,
      activeColor: STRATEGY_META[s].activeColor,
    })),
  ]

  const handleSelect = (id: StrategyOrAll) => {
    setSelectedStrategy(id)
    onChange?.(id)
  }

  return (
    <div className={clsx('flex items-center overflow-x-auto flex-nowrap md:flex-wrap', className)} style={{ gap: '8px' }}>
      {tabs.map(({ id, label, shortLabel, color }) => {
        const isActive = selectedStrategy === id
        const badge = badges?.[id]

        return (
          <button
            key={id}
            onClick={() => handleSelect(id)}
            title={compact ? label : undefined}
            style={isActive ? ACTIVE_STYLE : INACTIVE_STYLE}
          >
            <span
              style={{
                width: '5px',
                height: '5px',
                borderRadius: '50%',
                flexShrink: 0,
                backgroundColor: isActive ? '#00C896' : color,
              }}
            />

            {compact ? shortLabel : label}

            {badge !== undefined && (
              <span
                style={
                  isActive
                    ? { backgroundColor: 'rgba(0,200,150,0.15)', color: '#00C896', padding: '1px 5px', borderRadius: '4px', fontSize: '9px', fontWeight: 700, lineHeight: 1 }
                    : { backgroundColor: '#1A1D24', color: '#4B5563', padding: '1px 5px', borderRadius: '4px', fontSize: '9px', fontWeight: 700, lineHeight: 1 }
                }
              >
                {badge}
              </span>
            )}
          </button>
        )
      })}

      <span className="ml-auto text-[9px] text-text-muted uppercase tracking-[0.1em] hidden sm:block">
        {context === 'live' ? 'Live Filter' : context === 'backtest' ? 'Strategy' : 'Configure'}
      </span>
    </div>
  )
}
