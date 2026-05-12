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
    <div className={clsx('flex items-center gap-1 overflow-x-auto flex-nowrap md:flex-wrap', className)}>
      {tabs.map(({ id, label, shortLabel, color, activeColor }) => {
        const isActive = selectedStrategy === id
        const badge = badges?.[id]

        return (
          <button
            key={id}
            onClick={() => handleSelect(id)}
            title={compact ? label : undefined}
            className={clsx(
              'flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-[11px] font-medium',
              'border transition-all duration-150 whitespace-nowrap',
              isActive
                ? 'border-border-hover bg-surface-2'
                : 'border-transparent text-text-muted hover:text-text-secondary hover:bg-surface-2',
            )}
            style={isActive ? { color: activeColor } : undefined}
          >
            <span
              className="w-[5px] h-[5px] rounded-full shrink-0"
              style={{ backgroundColor: isActive ? activeColor : color }}
            />

            {compact ? shortLabel : label}

            {badge !== undefined && (
              <span
                className="ml-0.5 px-1.5 py-0.5 rounded text-[9px] font-bold leading-none"
                style={
                  isActive
                    ? { backgroundColor: `${color}33`, color: activeColor }
                    : { backgroundColor: '#1A1D24', color: '#4B5563' }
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
