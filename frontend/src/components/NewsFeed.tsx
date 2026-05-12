import { useEffect } from 'react'
import { AlertTriangle, Clock } from 'lucide-react'
import clsx from 'clsx'
import { useAppStore } from '../store/appStore'
import { getNewsHeadlines, getEconomicCalendar } from '../utils/api'

export default function NewsFeed() {
  const { headlines, economicEvents, minutesToNextNews, setHeadlines, setEconomicEvents } = useAppStore()

  useEffect(() => {
    const load = async () => {
      try {
        const [newsRes, calRes] = await Promise.all([
          getNewsHeadlines(15),
          getEconomicCalendar(),
        ])
        setHeadlines(newsRes.data.headlines)
        setEconomicEvents(calRes.data.events, calRes.data.minutes_to_next_high_impact)
      } catch {}
    }
    load()
    const interval = setInterval(load, 60000)
    return () => clearInterval(interval)
  }, [])

  return (
    <div className="bg-surface rounded-xl border border-border flex flex-col h-full overflow-hidden">
      {/* Header */}
      <div className="flex items-center justify-between px-3 py-2 border-b border-border shrink-0">
        <span className="text-[10px] text-text-muted font-medium uppercase tracking-[0.1em]">News Feed</span>
        {minutesToNextNews != null && minutesToNextNews <= 60 && (
          <div className="flex items-center gap-1 text-[10px] text-warn">
            <Clock size={9} />
            <span>{minutesToNextNews}m</span>
          </div>
        )}
      </div>

      {/* Economic Events */}
      {economicEvents.length > 0 && (
        <div className="border-b border-border px-3 py-2 shrink-0">
          <div className="text-[9px] text-text-muted uppercase tracking-wider mb-1.5">Upcoming</div>
          <div className="space-y-1.5">
            {economicEvents.slice(0, 3).map((event, i) => (
              <div key={i} className="flex items-center gap-2 text-[11px]">
                <div className={clsx('w-[5px] h-[5px] rounded-full shrink-0',
                  event.impact === 'high' || event.impact === '3' ? 'bg-bear' :
                  event.impact === 'medium' || event.impact === '2' ? 'bg-warn' :
                  'bg-text-muted'
                )} />
                <span className="text-text-secondary truncate">{event.event}</span>
                <span className="text-text-muted ml-auto shrink-0 font-mono text-[10px]">{event.time?.slice(11, 16) || ''}</span>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Headlines */}
      <div className="overflow-y-auto flex-1">
        {headlines.length === 0 ? (
          <div className="flex items-center justify-center h-full text-text-muted text-[11px]">
            No headlines available
          </div>
        ) : (
          <div className="divide-y divide-border">
            {headlines.map((h, i) => (
              <div key={i} className="px-3 py-2 hover:bg-[rgba(255,255,255,0.02)] transition-all duration-150">
                <div className="flex items-start gap-2">
                  {h.is_high_impact && (
                    <AlertTriangle size={10} className="text-warn shrink-0 mt-0.5" />
                  )}
                  <div className="min-w-0">
                    <p className={clsx(
                      'text-[11px] leading-relaxed line-clamp-2',
                      h.is_high_impact ? 'text-text-primary' : 'text-text-secondary',
                    )}>{h.headline}</p>
                    <div className="flex items-center gap-2 mt-1">
                      <span className="text-[9px] text-text-muted">{h.source}</span>
                      {h.datetime && (
                        <span className="text-[9px] text-text-muted font-mono">
                          {typeof h.datetime === 'number'
                            ? new Date(h.datetime * 1000).toLocaleTimeString('en-US', { hour: '2-digit', minute: '2-digit' })
                            : h.datetime.slice(11, 16)
                          }
                        </span>
                      )}
                    </div>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
