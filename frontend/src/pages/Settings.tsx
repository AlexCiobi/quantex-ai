/**
 * Page 6 — Settings (/settings)
 *
 * Layout:
 *   Top  : StrategySelector (context="settings") — shows per-strategy config
 *   Body : global settings sections + per-strategy params panel
 */

import { useEffect, useState } from 'react'
import { Save, Check } from 'lucide-react'
import StrategySelector from '../components/StrategySelector'
import { useAppStore } from '../store/appStore'
import { getSettings, updateSettings } from '../utils/api'
import { STRATEGY_META } from '../types'
import type { Strategy } from '../types'

// ── Field helpers ─────────────────────────────────────────────────────────────

const inputClass = 'w-full bg-surface border border-border rounded-lg px-3 py-2 text-sm text-text-primary focus:border-accent focus:outline-none'

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="bg-surface rounded-xl border border-border p-3 md:p-5">
      <div className="text-sm font-semibold text-text-primary mb-3 md:mb-4 pb-2 border-b border-border">{title}</div>
      <div className="grid grid-cols-1 md:grid-cols-2 gap-3 md:gap-4">{children}</div>
    </div>
  )
}

function Field({ label, hint, children }: { label: string; hint?: string; children: React.ReactNode }) {
  return (
    <div>
      <label className="text-xs text-text-secondary font-medium mb-1 block">{label}</label>
      {children}
      {hint && <div className="text-[10px] text-text-muted mt-0.5">{hint}</div>}
    </div>
  )
}

// ── Per-strategy config panels ────────────────────────────────────────────────

function SMCConfig({ form, set }: { form: any; set: any }) {
  return (
    <Section title="SMC — Smart Money Concepts">
      <Field label="Min Confluences" hint="Minimum overlapping signals required">
        <select value={form.smc_min_confluences ?? 2} onChange={set('smc_min_confluences')} className={inputClass}>
          {[1, 2, 3, 4].map(n => <option key={n} value={n}>{n}</option>)}
        </select>
      </Field>
      <Field label="Entry Timeframe">
        <select value={form.entry_tf ?? '5m'} onChange={set('entry_tf')} className={inputClass}>
          {['1m', '5m', '15m', '1h'].map(tf => <option key={tf} value={tf}>{tf}</option>)}
        </select>
      </Field>
      <Field label="HTF Bias Timeframe">
        <select value={form.htf_tf ?? '1D'} onChange={set('htf_tf')} className={inputClass}>
          {['4h', '1D', '1W'].map(tf => <option key={tf} value={tf}>{tf}</option>)}
        </select>
      </Field>
      <Field label="Session Filter">
        <div className="flex flex-wrap gap-2 mt-1">
          {['LONDON', 'NY_OPEN', 'NY_PM', 'ASIA'].map(s => {
            const sessions: string[] = form.smc_sessions ?? ['LONDON', 'NY_OPEN', 'NY_PM']
            return (
              <label key={s} className="flex items-center gap-1.5 cursor-pointer">
                <input
                  type="checkbox"
                  checked={sessions.includes(s)}
                  className="accent-accent"
                  onChange={() => {}}
                />
                <span className="text-xs text-text-secondary">{s}</span>
              </label>
            )
          })}
        </div>
      </Field>
    </Section>
  )
}

function ContinuationConfig({ form, set }: { form: any; set: any }) {
  return (
    <Section title="Continuation — Trend Continuation">
      <Field label="EMA Fast Period" hint="Default: 20">
        <input type="number" value={form.cont_ema_fast ?? 20} onChange={set('cont_ema_fast')} className={inputClass} />
      </Field>
      <Field label="EMA Slow Period" hint="Default: 50">
        <input type="number" value={form.cont_ema_slow ?? 50} onChange={set('cont_ema_slow')} className={inputClass} />
      </Field>
      <Field label="Min Momentum Score" hint="0–100, default: 60">
        <input type="number" min={0} max={100} value={form.cont_min_momentum ?? 60} onChange={set('cont_min_momentum')} className={inputClass} />
      </Field>
      <Field label="ATR Multiplier" hint="SL distance from entry, default: 1.5">
        <input type="number" step="0.1" value={form.cont_atr_mult ?? 1.5} onChange={set('cont_atr_mult')} className={inputClass} />
      </Field>
    </Section>
  )
}

function BreakoutConfig({ form, set }: { form: any; set: any }) {
  return (
    <Section title="Breakout — Structure Breakouts">
      <Field label="Lookback Periods" hint="Bars to look back for structure, default: 20">
        <input type="number" value={form.bo_lookback ?? 20} onChange={set('bo_lookback')} className={inputClass} />
      </Field>
      <Field label="Volume Confirmation" hint="Require above-average volume">
        <label className="flex items-center gap-2 cursor-pointer mt-1">
          <input type="checkbox" checked={form.bo_volume_confirm ?? true} onChange={() => {}} className="w-4 h-4 accent-accent" />
          <span className="text-sm text-text-secondary">{form.bo_volume_confirm ?? true ? 'Enabled' : 'Disabled'}</span>
        </label>
      </Field>
      <Field label="Min Breakout ATR" hint="Minimum candle size as ATR multiple, default: 0.5">
        <input type="number" step="0.1" value={form.bo_min_atr ?? 0.5} onChange={set('bo_min_atr')} className={inputClass} />
      </Field>
      <Field label="Retest Wait (bars)" hint="Wait for retest before entry, 0 = immediate, default: 3">
        <input type="number" value={form.bo_retest_bars ?? 3} onChange={set('bo_retest_bars')} className={inputClass} />
      </Field>
    </Section>
  )
}

function SupplyDemandConfig({ form, set }: { form: any; set: any }) {
  return (
    <Section title="S&D Zones — Supply & Demand">
      <Field label="Zone Freshness (bars)" hint="Max bars since zone formation, default: 100">
        <input type="number" value={form.sd_zone_freshness ?? 100} onChange={set('sd_zone_freshness')} className={inputClass} />
      </Field>
      <Field label="Min Zone Strength" hint="0–100 score threshold, default: 60">
        <input type="number" min={0} max={100} value={form.sd_min_strength ?? 60} onChange={set('sd_min_strength')} className={inputClass} />
      </Field>
      <Field label="Entry ATR Multiplier" hint="SL below/above zone edge × ATR, default: 0.3">
        <input type="number" step="0.1" value={form.sd_sl_atr_mult ?? 0.3} onChange={set('sd_sl_atr_mult')} className={inputClass} />
      </Field>
      <Field label="Max Zone Tests" hint="Skip zones tested more than N times, default: 3">
        <input type="number" value={form.sd_max_tests ?? 3} onChange={set('sd_max_tests')} className={inputClass} />
      </Field>
    </Section>
  )
}

function NewsConfig({ form, set }: { form: any; set: any }) {
  return (
    <Section title="News — Post-News Continuation">
      <Field label="News Sensitivity">
        <select value={form.news_sensitivity ?? 'HIGH'} onChange={set('news_sensitivity')} className={inputClass}>
          {['OFF', 'LOW', 'HIGH'].map(s => <option key={s} value={s}>{s}</option>)}
        </select>
      </Field>
      <Field label="Min Reaction ATR ×" hint="Reaction candle must be ≥ N × ATR, default: 1.5">
        <input type="number" step="0.1" value={form.news_min_reaction_atr ?? 1.5} onChange={set('news_min_reaction_atr')} className={inputClass} />
      </Field>
      <Field label="Entry Candles After" hint="Enter 1–N candles after reaction, default: 3">
        <input type="number" value={form.news_candles_after ?? 3} onChange={set('news_candles_after')} className={inputClass} />
      </Field>
      <Field label="Min Confluence Score" hint="0–100, default: 50">
        <input type="number" min={0} max={100} value={form.news_min_confluence ?? 50} onChange={set('news_min_confluence')} className={inputClass} />
      </Field>
    </Section>
  )
}

// ── Main component ────────────────────────────────────────────────────────────

export default function Settings() {
  const { selectedStrategy } = useAppStore()
  const [form, setForm] = useState<Record<string, any>>({
    account_size: 100000,
    risk_pct: 1.0,
    min_rr: 2.0,
    entry_tf: '5m',
    htf_tf: '1D',
    min_confluences: 2,
    news_sensitivity: 'HIGH',
    ibkr_host: '127.0.0.1',
    ibkr_port: 7497,
    paper_mode: true,
    sound_alerts: true,
    anthropic_api_key: '',
    finnhub_api_key: '',
  })
  const [saved, setSaved] = useState(false)

  useEffect(() => {
    getSettings().then(r => setForm(f => ({ ...f, ...r.data }))).catch(() => {})
  }, [])

  const set = (key: string) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => {
    const value = e.target.type === 'checkbox'
      ? (e.target as HTMLInputElement).checked
      : e.target.type === 'number' ? +e.target.value : e.target.value
    setForm(f => ({ ...f, [key]: value }))
  }

  const handleSave = async () => {
    try {
      await updateSettings(form)
      setSaved(true)
      setTimeout(() => setSaved(false), 2000)
    } catch {}
  }

  // Active strategy for per-strategy panel (not 'ALL')
  const activeStrategy: Strategy | null = selectedStrategy === 'ALL' ? null : selectedStrategy as Strategy
  const meta = activeStrategy ? STRATEGY_META[activeStrategy] : null

  return (
    <div className="p-3 md:p-4 h-full overflow-y-auto max-w-3xl space-y-3 md:space-y-4">
      <div className="text-sm font-semibold text-text-primary">Settings</div>

      {/* Strategy selector */}
      <div className="bg-surface rounded-xl border border-border p-3">
        <div className="text-xs text-text-muted mb-2">Per-strategy configuration</div>
        <StrategySelector context="settings" showAll={false} compact />
      </div>

      {/* Per-strategy config */}
      {activeStrategy === 'SMC' && <SMCConfig form={form} set={set} />}
      {activeStrategy === 'CONTINUATION' && <ContinuationConfig form={form} set={set} />}
      {activeStrategy === 'BREAKOUT' && <BreakoutConfig form={form} set={set} />}
      {activeStrategy === 'SUPPLY_DEMAND' && <SupplyDemandConfig form={form} set={set} />}
      {activeStrategy === 'NEWS' && <NewsConfig form={form} set={set} />}

      {/* Global trading */}
      <Section title="Global Trading Defaults">
        <Field label="Account Size (USD)">
          <input type="number" value={form.account_size} onChange={set('account_size')} className={inputClass} />
        </Field>
        <Field label="Risk Per Trade (%)" hint="Default: 1%">
          <input type="number" step="0.1" value={form.risk_pct} onChange={set('risk_pct')} className={inputClass} />
        </Field>
        <Field label="Minimum RR Ratio" hint="Default: 2.0">
          <input type="number" step="0.1" value={form.min_rr} onChange={set('min_rr')} className={inputClass} />
        </Field>
        <Field label="Sound Alerts">
          <label className="flex items-center gap-2 cursor-pointer mt-1">
            <input type="checkbox" checked={form.sound_alerts} onChange={set('sound_alerts')} className="w-4 h-4 accent-accent" />
            <span className="text-sm text-text-secondary">{form.sound_alerts ? 'Enabled' : 'Disabled'}</span>
          </label>
        </Field>
      </Section>

      {/* IBKR */}
      <Section title="Interactive Brokers Connection">
        <Field label="TWS/Gateway Host" hint="Default: 127.0.0.1">
          <input type="text" value={form.ibkr_host} onChange={set('ibkr_host')} className={inputClass} />
        </Field>
        <Field label="Port" hint="Paper TWS: 7497 | Live TWS: 7496 | Paper GW: 4002 | Live GW: 4001">
          <input type="number" value={form.ibkr_port} onChange={set('ibkr_port')} className={inputClass} />
        </Field>
        <Field label="Paper Trading Mode">
          <label className="flex items-center gap-2 cursor-pointer mt-1">
            <input type="checkbox" checked={form.paper_mode} onChange={set('paper_mode')} className="w-4 h-4 accent-accent" />
            <span className={`text-sm font-semibold ${form.paper_mode ? 'text-warn' : 'text-bear'}`}>
              {form.paper_mode ? 'PAPER MODE — No real money' : 'LIVE MODE — Real money!'}
            </span>
          </label>
        </Field>
      </Section>

      {/* API Keys */}
      <Section title="API Keys">
        <Field label="Anthropic API Key" hint="Required for AI trade analysis">
          <input type="password" value={form.anthropic_api_key} onChange={set('anthropic_api_key')} placeholder="sk-ant-…" className={inputClass} />
        </Field>
        <Field label="Finnhub API Key" hint="For live news and economic calendar">
          <input type="password" value={form.finnhub_api_key} onChange={set('finnhub_api_key')} placeholder="your_key" className={inputClass} />
        </Field>
      </Section>

      <div className="flex items-center gap-3 pb-4">
        <button
          onClick={handleSave}
          className="flex items-center gap-2 px-6 py-2.5 bg-accent hover:bg-accent-hover text-bg rounded-lg font-bold text-sm transition-all"
        >
          {saved ? <><Check size={14} /> Saved!</> : <><Save size={14} /> Save Settings</>}
        </button>
      </div>
    </div>
  )
}
