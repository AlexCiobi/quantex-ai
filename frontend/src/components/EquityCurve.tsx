import { useEffect, useRef } from 'react'
import { createChart, LineStyle, Time } from 'lightweight-charts'

interface EquityCurveProps {
  data: Array<{ timestamp: string; equity: number }>
  initialEquity: number
  height?: number
}

export default function EquityCurve({ data, initialEquity, height = 160 }: EquityCurveProps) {
  const containerRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!containerRef.current || !data.length) return
    const container = containerRef.current

    const chart = createChart(container, {
      width: container.clientWidth,
      height,
      layout: {
        background: { color: '#0d0821' },
        textColor: '#6b7280',
        fontSize: 10,
        fontFamily: 'JetBrains Mono, monospace',
      },
      grid: {
        vertLines: { color: 'rgba(255,255,255,0.05)', style: LineStyle.Solid },
        horzLines: { color: 'rgba(255,255,255,0.05)', style: LineStyle.Solid },
      },
      rightPriceScale: {
        borderColor: 'rgba(255,255,255,0.07)',
      },
      timeScale: {
        borderColor: 'rgba(255,255,255,0.07)',
        timeVisible: true,
      },
    })

    const series = chart.addAreaSeries({
      lineColor: '#a78bfa',
      topColor: 'rgba(167,139,250,0.2)',
      bottomColor: 'rgba(167,139,250,0.0)',
      lineWidth: 2,
    })

    const seriesData = data.map(d => ({
      time: Math.floor(new Date(d.timestamp).getTime() / 1000) as Time,
      value: d.equity,
    })).sort((a, b) => (a.time as number) - (b.time as number))

    series.setData(seriesData)
    chart.timeScale().fitContent()

    const ro = new ResizeObserver(() => chart.applyOptions({ width: container.clientWidth }))
    ro.observe(container)

    return () => {
      ro.disconnect()
      chart.remove()
    }
  }, [data, height])

  return <div ref={containerRef} style={{ height }} className="rounded-xl overflow-hidden" />
}
