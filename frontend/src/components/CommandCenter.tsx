import React, { useEffect, useRef, useState } from 'react'
import {
  AlertCircle,
  Download,
  Maximize2,
  Play,
  Search,
  Square,
  X,
} from 'lucide-react'
import { CommandCenterOverview, api } from '../api/client'
import { downloadCsv } from '../utils/csv'
import { formatUserError } from '../utils/errors'
import { usePersistedState } from '../utils/usePersistedState'

export type DeskTheme = 'desk' | 'terminal'

interface Props {
  lang: 'ar' | 'en'
  theme: DeskTheme
  brokerId: string
  data: CommandCenterOverview | null
  timeframe: '1D' | '1W' | '1M'
  onTimeframeChange: (tf: '1D' | '1W' | '1M') => void
  activityWindow: '30m' | '3h' | 'Day'
  onActivityWindowChange: (w: '30m' | '3h' | 'Day') => void
  onRefreshOverview: () => Promise<void>
}

type CurrencyCode = 'USD' | 'SAR' | 'EUR'
type BlotterFilter = 'all' | 'opened' | 'closed'

const FX_RATES: Record<CurrencyCode, { rate: number; symbol: string }> = {
  USD: { rate: 1.0, symbol: '$' },
  SAR: { rate: 3.75, symbol: 'SAR ' },
  EUR: { rate: 0.92, symbol: '€' },
}

export const CommandCenter: React.FC<Props> = ({
  lang,
  theme,
  brokerId,
  data,
  timeframe,
  onTimeframeChange,
  activityWindow,
  onActivityWindowChange,
  onRefreshOverview,
}) => {
  const [currency, setCurrency] = usePersistedState<CurrencyCode>('mbtb_cc_currency_v2', 'USD')
  const [blotterFilter, setBlotterFilter] = usePersistedState<BlotterFilter>('mbtb_cc_filter', 'all')
  const [symbolFilter, setSymbolFilter] = usePersistedState('mbtb_cc_symbol', '')
  const [metricsTab, setMetricsTab] = usePersistedState<'quality' | 'limits'>('mbtb_cc_metrics_tab', 'quality')

  const [hoverIdx, setHoverIdx] = useState<number | null>(null)
  const [expandedTape, setExpandedTape] = useState(false)
  const [notice, setNotice] = useState<string | null>(null)
  const [busyAction, setBusyAction] = useState<string | null>(null)

  const searchInputRef = useRef<HTMLInputElement | null>(null)

  const t = (ar: string, en: string) => (lang === 'ar' ? ar : en)
  const isTerminal = theme === 'terminal'

  // Keyboard shortcuts: '/' focuses Symbol search, 'Esc' closes expanded blotter
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && expandedTape) {
        setExpandedTape(false)
        return
      }
      if (
        e.key === '/' &&
        document.activeElement?.tagName !== 'INPUT' &&
        document.activeElement?.tagName !== 'TEXTAREA' &&
        document.activeElement?.tagName !== 'SELECT'
      ) {
        e.preventDefault()
        searchInputRef.current?.focus()
        searchInputRef.current?.select()
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [expandedTape])

  const handleSessionToggle = async (symbol: string, active: boolean) => {
    setBusyAction(symbol)
    setNotice(null)
    try {
      const sleeveId = `${brokerId}:${symbol.toUpperCase()}`
      if (active) {
        await api.stopBot(sleeveId)
      } else {
        await api.startBot({
          broker_id: brokerId,
          strategy_id: 'ema_crossover',
          symbol,
          interval: '15m',
          poll_seconds: 15,
          cooldown_seconds: 30,
        })
      }
      await onRefreshOverview()
    } catch (err) {
      setNotice(formatUserError(err, lang))
    } finally {
      setBusyAction(null)
    }
  }

  const fmtMoney = (usdValue: number, signed = false, decimals = 2) => {
    const cfg = FX_RATES[currency]
    const converted = usdValue * cfg.rate
    const sign = signed ? (converted > 0 ? '+' : converted < 0 ? '-' : '') : converted < 0 ? '-' : ''
    return `${sign}${cfg.symbol}${Math.abs(converted).toLocaleString('en-US', {
      minimumFractionDigits: decimals,
      maximumFractionDigits: decimals,
    })}`
  }

  const fmtUsdRaw = (usdValue: number, signed = false) => {
    const sign = signed ? (usdValue > 0 ? '+' : usdValue < 0 ? '-' : '') : usdValue < 0 ? '-' : ''
    return `${sign}$${Math.abs(usdValue).toLocaleString('en-US', {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    })}`
  }

  // Theme tokens (Desk: Slate/Emerald/Violet vs Terminal: Charcoal/Bloomberg Gold)
  const cardCls = isTerminal
    ? 'rounded border border-[#2f3337] bg-[#141719]'
    : 'rounded-xl border border-[#232b3e] bg-[#111622]'
  const sectionTitleCls = isTerminal
    ? 'flex items-center gap-2 text-[11px] font-bold uppercase tracking-wider text-slate-100'
    : 'text-xs font-semibold text-slate-200'
  const activePillCls = isTerminal
    ? 'bg-[#ffbd59] text-[#141414] font-bold'
    : 'bg-[#343052] text-[#cec5ff] font-semibold'
  const accentColor = isTerminal ? '#ffbd59' : '#a69aff'

  const renderTitle = (title: string) => (
    <h3 className={sectionTitleCls}>
      {isTerminal && <span className="inline-block h-2.5 w-[3px] bg-[#ffbd59]" />}
      {title}
    </h3>
  )

  // Equity curve geometry
  const curve = data?.equity_curve || []
  const svgW = 680
  const svgH = 215
  const padL = 14
  const padR = 84
  const padT = 16
  const padB = 28
  const plotW = svgW - padL - padR
  const plotH = svgH - padT - padB

  const eqVals = curve.map((p) => p.equity)
  const rawMin = eqVals.length ? Math.min(...eqVals) : 0
  const rawMax = eqVals.length ? Math.max(...eqVals) : 100
  const eqPad = Math.max((rawMax - rawMin) * 0.12, 10)
  const minEq = rawMin - eqPad
  const maxEq = rawMax + eqPad
  const spanEq = maxEq - minEq || 1

  const coords = curve.map((p, idx) => {
    const x = padL + (curve.length > 1 ? (idx / (curve.length - 1)) * plotW : plotW / 2)
    const y = padT + plotH - ((p.equity - minEq) / spanEq) * plotH
    return { x, y, point: p }
  })

  const linePath = coords.map((c, i) => `${i === 0 ? 'M' : 'L'}${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(' ')
  const areaPath = coords.length
    ? `${linePath} L${coords[coords.length - 1].x.toFixed(1)},${(padT + plotH).toFixed(1)} L${coords[0].x.toFixed(1)},${(padT + plotH).toFixed(1)} Z`
    : ''

  const currentIdx =
    hoverIdx !== null && coords[hoverIdx]
      ? hoverIdx
      : coords.length
      ? coords.length - 1
      : null
  const activePoint = currentIdx !== null ? coords[currentIdx] : null

  const onChartPointerMove = (e: React.MouseEvent<SVGSVGElement>) => {
    if (!coords.length) return
    const svg = e.currentTarget
    const ctm = svg.getScreenCTM()
    if (!ctm) return
    const pt = svg.createSVGPoint()
    pt.x = e.clientX
    pt.y = e.clientY
    const relX = pt.matrixTransform(ctm.inverse()).x
    const clamped = Math.max(padL, Math.min(padL + plotW, relX))
    const ratio = (clamped - padL) / plotW
    const idx = Math.round(ratio * (coords.length - 1))
    setHoverIdx(Math.max(0, Math.min(coords.length - 1, idx)))
  }

  const onChartKeyDown = (e: React.KeyboardEvent<SVGSVGElement>) => {
    if (!coords.length) return
    if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
      e.preventDefault()
      const base = currentIdx ?? coords.length - 1
      const delta = e.key === 'ArrowLeft' ? -1 : 1
      setHoverIdx(Math.max(0, Math.min(coords.length - 1, base + delta)))
    }
  }

  const ended = data?.how_trades_ended
  const endedTotal = Math.max(ended?.total || 0, 1)
  const targetPct = ended ? Math.round((ended.hit_target / endedTotal) * 100) : 0
  const stopPct = ended ? Math.round((ended.hit_stop / endedTotal) * 100) : 0
  const earlyPct = ended && ended.total > 0 ? Math.max(0, 100 - targetPct - stopPct) : 0

  const maxSymbolAbs = Math.max(...(data?.symbol_breakdown.map((s) => Math.abs(s.pnl)) || [1]), 1)
  const activityBars = data?.activity.bars || []
  const maxAct = Math.max(...activityBars.map((b) => b.total), 2)

  const closedResults = data?.closed_trade_results || []
  const closedTotalPnl = closedResults.reduce((acc, r) => acc + r.pnl, 0)
  const maxClosedAbs = Math.max(...closedResults.map((c) => Math.abs(c.pnl)), 10)
  const runningVals = closedResults.map((c) => c.running_total)
  const minRun = runningVals.length ? Math.min(0, ...runningVals) : 0
  const maxRun = runningVals.length ? Math.max(10, ...runningVals) : 10

  // Filtered Trade Blotter rows
  const filteredTrades = (data?.trades_tape || []).filter((row) => {
    const isClosed = row.realized_pnl !== null || row.tag.startsWith('CLOSE')
    if (blotterFilter === 'opened' && isClosed) return false
    if (blotterFilter === 'closed' && !isClosed) return false
    if (symbolFilter.trim() && !row.symbol.toUpperCase().includes(symbolFilter.trim().toUpperCase())) {
      return false
    }
    return true
  })

  const exportBlotterCsv = () => {
    downloadCsv(
      `blotter_${brokerId}_${blotterFilter}.csv`,
      ['ID', 'Time', 'Timestamp', 'Side', 'Symbol', 'Quantity', 'Price', 'Status', 'Realized PnL'],
      filteredTrades.map((row) => [
        row.id,
        row.time,
        row.timestamp,
        row.tag,
        row.symbol,
        row.quantity,
        row.price,
        row.status,
        row.realized_pnl ?? '',
      ])
    )
  }

  const badgeCls = (tag: string) => {
    if (tag === 'LONG')
      return isTerminal
        ? 'text-emerald-400 font-bold'
        : 'rounded bg-emerald-500/15 px-1.5 py-0.5 text-emerald-300 font-semibold'
    if (tag === 'SHORT')
      return isTerminal
        ? 'text-rose-400 font-bold'
        : 'rounded bg-rose-500/15 px-1.5 py-0.5 text-rose-300 font-semibold'
    return isTerminal
      ? 'text-sky-300 font-bold'
      : 'rounded bg-[#2b2747] px-1.5 py-0.5 text-[#c4baff] font-semibold'
  }

  const shortSide = (tag: string) => {
    if (tag.startsWith('CLOSE')) return 'CLOSE'
    return tag
  }

  const cashPct = data?.account.cash_pct ?? 100
  const tradesPct = data?.account.trades_pct ?? 0

  return (
    <div className="space-y-3">
      {/* Market Sessions Strip */}
      <div className="flex flex-wrap items-center gap-2">
        {(data?.sessions || []).map((sess) => (
          <div
            key={sess.id}
            className={`flex items-center gap-2 px-3 py-1.5 text-xs ${cardCls}`}
          >
            <span className="font-semibold text-slate-200">{sess.label}</span>
            <span className={`font-mono text-[11px] ${sess.active ? 'text-emerald-400' : 'text-slate-400'}`}>
              ● {sess.status}
            </span>
            <button
              disabled={busyAction === sess.symbol}
              onClick={() => void handleSessionToggle(sess.symbol, sess.active)}
              className={`inline-flex items-center gap-1 rounded px-2 py-0.5 text-[11px] font-medium transition ${
                sess.active
                  ? 'border border-rose-500/40 bg-rose-500/15 text-rose-300 hover:bg-rose-500/25'
                  : isTerminal
                  ? 'border border-[#3a3f44] bg-[#202427] text-slate-200 hover:border-[#ffbd59] hover:text-[#ffbd59]'
                  : 'border border-[#2b354d] bg-[#161e2e] text-slate-200 hover:border-emerald-500/40 hover:text-emerald-300'
              }`}
            >
              {sess.active ? <Square className="h-2.5 w-2.5" /> : <Play className="h-2.5 w-2.5" />}
              {sess.active ? t('إيقاف', 'Pause') : t('تشغيل', 'Run')}
            </button>
          </div>
        ))}
      </div>

      {notice && (
        <div className="flex items-start justify-between gap-3 rounded-lg border border-rose-500/35 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-100">
          <div className="flex items-start gap-2">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
            <span>{notice}</span>
          </div>
          <button onClick={() => setNotice(null)} className="text-rose-300 hover:text-white">
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {/* Main 3-Column Institutional Grid */}
      <div className="grid grid-cols-1 gap-3 xl:grid-cols-12">
        {/* LEFT COLUMN */}
        <div className="space-y-3 xl:col-span-3">
          {/* Account Equity + Currency Switcher */}
          <div
            className={`p-4 tabular-nums ${cardCls} ${
              isTerminal
                ? 'border-t-2 border-t-[#ffbd59] bg-gradient-to-br from-[#23201b] to-[#141719]'
                : 'border-[#3d395c] bg-gradient-to-br from-[#21213d] to-[#131827]'
            }`}
          >
            <div className="flex items-center justify-between gap-2">
              {renderTitle(t('رصيد الحساب', 'Account equity'))}
              <select
                value={currency}
                onChange={(e) => setCurrency(e.target.value as CurrencyCode)}
                aria-label="Display currency"
                className="rounded border border-[#353d4e] bg-[#0d1119] px-2 py-0.5 font-mono text-[11px] font-semibold text-slate-200"
              >
                <option value="USD">USD</option>
                <option value="SAR">SAR</option>
                <option value="EUR">EUR</option>
              </select>
            </div>
            <div dir="ltr" className="mt-1.5 font-mono text-2xl font-bold tracking-tight text-white">
              {data ? fmtMoney(data.account.equity) : fmtMoney(0)}
            </div>
            <div dir="ltr" className="mt-0.5 font-mono text-[11px] text-slate-400">
              {currency !== 'USD' && data ? `${fmtUsdRaw(data.account.equity)} · ` : ''}
              {t('المتاح', 'Free')}: {data ? fmtMoney(data.account.cash_free) : fmtMoney(0)}
            </div>
            <div className="mt-3 flex items-center justify-between border-t border-white/10 pt-2.5 text-xs">
              <span className="text-slate-400">{t('ربح اليوم', "Today's P&L")}</span>
              <span
                dir="ltr"
                className={`font-mono font-semibold ${
                  (data?.account.today_pnl || 0) >= 0 ? 'text-emerald-400' : 'text-rose-400'
                }`}
              >
                {data
                  ? `${fmtMoney(data.account.today_pnl, true)} (${data.account.today_pnl_pct >= 0 ? '+' : ''}${data.account.today_pnl_pct}%)`
                  : `${fmtMoney(0)} (+0%)`}
              </span>
            </div>
          </div>

          {/* P&L by symbol (Interactive Cross-Filter!) */}
          <div className={`p-3.5 tabular-nums ${cardCls}`}>
            <div className="flex items-center justify-between">
              {renderTitle(t('توزيع الربح حسب الأصل', 'P&L by symbol'))}
              <span className="text-[10px] text-slate-500">
                {symbolFilter ? t('انقر للإلغاء', 'Click to clear') : t('انقر للفلترة', 'Click to filter')}
              </span>
            </div>
            <div className="mt-3 space-y-2">
              {!data?.symbol_breakdown.length ? (
                <p className="py-2 text-[11px] text-slate-500">
                  {t('افتح أو أغلق صفقة ليظهر التوزيع حسب الأصل.', 'Open or close a trade to see symbol P&L.')}
                </p>
              ) : (
                data.symbol_breakdown.map((item) => {
                  const pct = Math.max(6, Math.round((Math.abs(item.pnl) / maxSymbolAbs) * 100))
                  const pos = item.pnl >= 0
                  const selected = symbolFilter.toUpperCase() === item.symbol.toUpperCase()
                  return (
                    <div key={item.symbol} className="grid grid-cols-12 items-center gap-2 text-[11px]">
                      <button
                        onClick={() =>
                          setSymbolFilter((prev) =>
                            prev.toUpperCase() === item.symbol.toUpperCase() ? '' : item.symbol
                          )
                        }
                        className={`col-span-4 truncate text-start font-mono transition ${
                          selected
                            ? isTerminal
                              ? 'font-bold text-[#ffbd59] underline'
                              : 'font-bold text-[#c4baff] underline'
                            : 'text-slate-200 hover:text-white hover:underline'
                        }`}
                        title={t('فلترة جدول الصفقات بهذا الأصل', 'Filter Trade Blotter by this symbol')}
                      >
                        {item.symbol}
                      </button>
                      <div className="col-span-5 h-1.5 overflow-hidden rounded bg-[#1d2433]">
                        <div
                          className={`h-full rounded ${pos ? 'bg-emerald-400' : 'bg-rose-400'}`}
                          style={{ width: `${pct}%` }}
                        />
                      </div>
                      <span
                        dir="ltr"
                        className={`col-span-3 text-end font-mono font-medium ${
                          pos ? 'text-emerald-400' : 'text-rose-400'
                        }`}
                      >
                        {fmtMoney(item.pnl, true, 0)}
                      </span>
                    </div>
                  )
                })
              )}
            </div>
          </div>

          {/* Allocation Donut Ring */}
          <div className={`flex items-center gap-4 p-3.5 tabular-nums ${cardCls}`}>
            <div
              className="grid h-14 w-14 shrink-0 place-items-center rounded-full font-mono text-xs font-bold text-white"
              style={{
                background: `radial-gradient(closest-side, ${isTerminal ? '#141719' : '#111622'} 74%, transparent 76%), conic-gradient(${accentColor} ${cashPct}%, #45dfb3 0)`,
              }}
            >
              {Math.round(cashPct)}%
            </div>
            <div className="flex-1 space-y-1.5 text-[11px]">
              {renderTitle(t('توزيع السيولة', 'Allocation'))}
              <div className="flex items-center justify-between">
                <span style={{ color: accentColor }}>● {t('كاش متاح', 'Cash')}</span>
                <span className="font-mono font-semibold text-white">{cashPct}%</span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-emerald-400">● {t('مستثمر بالصفقات', 'Invested')}</span>
                <span className="font-mono font-semibold text-white">{tradesPct}%</span>
              </div>
            </div>
          </div>

          {/* Exit Breakdown */}
          <div className={`p-3.5 tabular-nums ${cardCls}`}>
            <div className="flex items-center justify-between">
              {renderTitle(t('كيف أُغلقت الصفقات', 'Exit breakdown'))}
              <span className="font-mono text-[10px] text-slate-400">
                {ended?.total ?? 0} {t('مغلقة', 'closed')}
              </span>
            </div>
            <div className="mt-2.5 flex h-1.5 w-full overflow-hidden rounded bg-[#1d2433]">
              <div className="bg-emerald-400" style={{ width: `${targetPct}%` }} />
              <div className="bg-rose-400" style={{ width: `${stopPct}%` }} />
              <div className="bg-slate-400" style={{ width: `${earlyPct}%` }} />
            </div>
            <div className="mt-2.5 space-y-1 text-[11px]">
              <div className="flex justify-between">
                <span className="text-emerald-400">{t('ضرب الهدف (TP)', 'Hit target')}</span>
                <span className="font-mono text-slate-200">{ended?.hit_target ?? 0} ({targetPct}%)</span>
              </div>
              <div className="flex justify-between">
                <span className="text-rose-400">{t('ضرب الستوب (SL)', 'Hit stop')}</span>
                <span className="font-mono text-slate-200">{ended?.hit_stop ?? 0} ({stopPct}%)</span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-400">{t('إغلاق يدوي/مبكر', 'Closed early')}</span>
                <span className="font-mono text-slate-200">{ended?.closed_early ?? 0} ({earlyPct}%)</span>
              </div>
              <div className="flex justify-between border-t border-white/5 pt-1.5 text-slate-400">
                <span>{t('متوسط الاحتفاظ', 'Avg hold')}</span>
                <span className="font-mono text-slate-200">{ended?.avg_hold_minutes ?? 0} m</span>
              </div>
            </div>
          </div>
        </div>

        {/* CENTER COLUMN */}
        <div className="space-y-3 xl:col-span-6">
          {/* Interactive Profit & Loss Chart */}
          <div className={`p-4 ${cardCls}`}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                {renderTitle(t('الأرباح والخسائر ونمو الرصيد', 'Profit & loss'))}
                <div className="flex rounded border border-[#252d3f] bg-[#0c1017] p-0.5 text-[10px]">
                  {(['1D', '1W', '1M'] as const).map((tf) => (
                    <button
                      key={tf}
                      onClick={() => onTimeframeChange(tf)}
                      className={`rounded px-2 py-0.5 font-mono transition ${
                        timeframe === tf ? activePillCls : 'text-slate-400 hover:text-white'
                      }`}
                    >
                      {tf}
                    </button>
                  ))}
                </div>
              </div>

              {activePoint && (
                <div dir="ltr" className="flex flex-wrap items-baseline gap-2 font-mono text-xs tabular-nums">
                  <span className="font-bold text-white">{fmtMoney(activePoint.point.equity)}</span>
                  <span className={activePoint.point.delta >= 0 ? 'text-emerald-400' : 'text-rose-400'}>
                    {fmtMoney(activePoint.point.delta, true)} ({activePoint.point.delta_pct >= 0 ? '+' : ''}
                    {activePoint.point.delta_pct}%)
                  </span>
                  <span className="text-[10px] text-slate-500">· {activePoint.point.label}</span>
                </div>
              )}
            </div>

            <div className="mt-3 w-full" dir="ltr">
              <svg
                direction="ltr"
                tabIndex={0}
                role="img"
                aria-label="Equity chart. Use Left and Right arrow keys to inspect."
                viewBox={`0 0 ${svgW} ${svgH}`}
                className="h-56 w-full cursor-crosshair select-none focus:outline-none"
                onMouseMove={onChartPointerMove}
                onMouseLeave={() => setHoverIdx(null)}
                onKeyDown={onChartKeyDown}
              >
                <defs>
                  <linearGradient id="ccEqFill" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="#10b981" stopOpacity="0.28" />
                    <stop offset="100%" stopColor="#10b981" stopOpacity="0.0" />
                  </linearGradient>
                </defs>

                {[0, 0.33, 0.66, 1].map((r) => {
                  const y = padT + r * plotH
                  const val = maxEq - r * spanEq
                  return (
                    <g key={r}>
                      <line
                        x1={padL}
                        x2={padL + plotW}
                        y1={y}
                        y2={y}
                        stroke="#1c2436"
                        strokeDasharray="3 3"
                      />
                      <text
                        x={padL + plotW + 8}
                        y={y + 3}
                        textAnchor="start"
                        fill="#64748b"
                        fontSize="9.5"
                        fontFamily="JetBrains Mono, monospace"
                      >
                        ${Math.round(val).toLocaleString()}
                      </text>
                    </g>
                  )
                })}

                {areaPath && <path d={areaPath} fill="url(#ccEqFill)" />}
                {linePath && <path d={linePath} fill="none" stroke="#10b981" strokeWidth="2" />}

                {activePoint && (
                  <g>
                    <line
                      x1={activePoint.x}
                      x2={activePoint.x}
                      y1={padT}
                      y2={padT + plotH}
                      stroke="#475569"
                      strokeDasharray="3 3"
                    />
                    <line
                      x1={padL}
                      x2={padL + plotW}
                      y1={activePoint.y}
                      y2={activePoint.y}
                      stroke="#475569"
                      strokeDasharray="3 3"
                    />
                    <circle
                      cx={activePoint.x}
                      cy={activePoint.y}
                      r="4.5"
                      fill="#0e131d"
                      stroke="#10b981"
                      strokeWidth="2.2"
                    />
                    <rect
                      x={padL + plotW + 4}
                      y={activePoint.y - 9}
                      width="74"
                      height="18"
                      rx="4"
                      fill="#10b981"
                    />
                    <text
                      x={padL + plotW + 41}
                      y={activePoint.y + 3.5}
                      textAnchor="middle"
                      fill="#022c22"
                      fontSize="9.5"
                      fontWeight="700"
                      fontFamily="JetBrains Mono, monospace"
                    >
                      ${Math.round(activePoint.point.equity).toLocaleString()}
                    </text>
                  </g>
                )}

                {coords.length >= 3 &&
                  [0, Math.floor(coords.length / 2), coords.length - 1].map((idx) => (
                    <text
                      key={idx}
                      x={coords[idx].x}
                      y={svgH - 6}
                      textAnchor={idx === 0 ? 'start' : idx === coords.length - 1 ? 'end' : 'middle'}
                      fill="#64748b"
                      fontSize="9.5"
                      fontFamily="JetBrains Mono, monospace"
                    >
                      {coords[idx].point.label}
                    </text>
                  ))}
              </svg>
            </div>
          </div>

          {/* Agent Activity */}
          <div className={`p-4 ${cardCls}`}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              {renderTitle(t('نشاط البوت والاستراتيجيات', 'Agent activity'))}
              <div className="flex rounded border border-[#252d3f] bg-[#0c1017] p-0.5 text-[10px]">
                {(['30m', '3h', 'Day'] as const).map((w) => (
                  <button
                    key={w}
                    onClick={() => onActivityWindowChange(w)}
                    className={`rounded px-2 py-0.5 font-mono transition ${
                      activityWindow === w ? activePillCls : 'text-slate-400 hover:text-white'
                    }`}
                  >
                    {w}
                  </button>
                ))}
              </div>
            </div>

            <div className="mt-3 grid grid-cols-2 gap-3 text-xs sm:grid-cols-4 tabular-nums">
              <div>
                <div className="text-[10px] text-slate-500">{t(`أحداث (${activityWindow})`, `Events (${activityWindow})`)}</div>
                <div className="font-mono text-sm font-semibold text-white">{data?.activity.events_count ?? 0}</div>
              </div>
              <div>
                <div className="text-[10px] text-slate-500">{t('البوتات النشطة', 'Active agents')}</div>
                <div className="font-mono text-sm font-semibold text-emerald-400">
                  {data ? `${data.activity.active_agents} / ${data.activity.total_agents}` : '0 / 3'}
                </div>
              </div>
              <div>
                <div className="text-[10px] text-slate-500">{t('آخر حدث', 'Last event')}</div>
                <div className="truncate font-mono text-sm font-semibold text-sky-300">
                  {data?.activity.last_event || 'IDLE'}
                </div>
              </div>
              <div>
                <div className="text-[10px] text-slate-500">{t('الاستراتيجية النشطة', 'Busiest agent')}</div>
                <div className="truncate font-mono text-sm font-semibold text-amber-300">
                  {data?.activity.busiest_agent || 'EMA'}
                </div>
              </div>
            </div>

            <div className="mt-3.5 flex h-24 items-end gap-1.5 rounded border border-white/5 bg-[#0a0d13] px-3 pt-4 pb-2">
              {activityBars.map((bar, idx) => {
                const sigH = Math.round((bar.signals / maxAct) * 100)
                const ordH = Math.round((bar.orders / maxAct) * 100)
                return (
                  <div
                    key={idx}
                    className="flex h-full flex-1 flex-col items-center justify-end"
                    title={`${bar.label}: ${bar.orders} orders, ${bar.signals} signals`}
                  >
                    <div className="flex w-full max-w-[18px] flex-col justify-end overflow-hidden rounded-t">
                      {bar.signals > 0 && (
                        <div className="w-full bg-yellow-300" style={{ height: `${Math.max(sigH, 12)}%` }} />
                      )}
                      {bar.orders > 0 && (
                        <div className="w-full bg-amber-500" style={{ height: `${Math.max(ordH, 14)}%` }} />
                      )}
                      {bar.total === 0 && <div className="h-[2px] w-full bg-[#1f293d]" />}
                    </div>
                  </div>
                )
              })}
            </div>
            <div className="mt-1.5 flex justify-between font-mono text-[10px] text-slate-500">
              <span>{activityBars[0]?.label || ''}</span>
              <span>
                <span className="text-amber-400">■ Orders</span> &nbsp;
                <span className="text-yellow-300">■ Signals</span>
              </span>
              <span>{t('الآن', 'Now')}</span>
            </div>
          </div>

          {/* Closed Trade Results + Labels + Running Total */}
          <div className={`p-4 ${cardCls}`}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              {renderTitle(t('نتائج الصفقات المغلقة', 'Closed trade results'))}
              <div className="flex items-center gap-3 text-[10px] text-slate-400">
                <span className="text-emerald-400">■ Target</span>
                <span className="text-emerald-300">— {t('التراكمي', 'Running total')}</span>
                <span
                  dir="ltr"
                  className={`font-mono text-xs font-bold ${
                    closedTotalPnl >= 0 ? 'text-emerald-400' : 'text-rose-400'
                  }`}
                >
                  {fmtMoney(closedTotalPnl, true)}
                </span>
              </div>
            </div>

            {closedResults.length === 0 ? (
              <div className="mt-3 flex h-28 items-center justify-center rounded border border-dashed border-[#232c40] text-xs text-slate-500">
                {t(
                  'أغلق صفقة واحدة على الأقل في تبويب التداول لبدء رسم نتائج الصفقات والمنحنى التراكمي.',
                  'Close at least one trade in Terminal to chart closed trade results.'
                )}
              </div>
            ) : (
              <>
                <div className="mt-3 h-28 w-full" dir="ltr">
                  <svg direction="ltr" viewBox="0 0 600 110" className="h-full w-full">
                    <line x1="0" x2="600" y1="62" y2="62" stroke="#1e273a" strokeDasharray="3 3" />
                    {closedResults.map((tr, i) => {
                      const slot = 600 / Math.max(closedResults.length, 1)
                      const barW = Math.min(36, slot * 0.55)
                      const x = i * slot + (slot - barW) / 2
                      const barH = Math.max(6, (Math.abs(tr.pnl) / maxClosedAbs) * 46)
                      const y = tr.pnl >= 0 ? 62 - barH : 62
                      const fill =
                        tr.outcome === 'target'
                          ? '#10b981'
                          : tr.outcome === 'stop'
                          ? '#f43f5e'
                          : tr.pnl >= 0
                          ? '#34d399'
                          : '#94a3b8'
                      return (
                        <rect key={tr.id || i} x={x} y={y} width={barW} height={barH} rx="3" fill={fill} opacity="0.88">
                          <title>{`${tr.symbol}: ${fmtUsdRaw(tr.pnl, true)} (${tr.outcome})`}</title>
                        </rect>
                      )
                    })}
                    {closedResults.length > 1 && (
                      <polyline
                        fill="none"
                        stroke="#6ee7b7"
                        strokeWidth="2"
                        points={closedResults
                          .map((tr, i) => {
                            const slot = 600 / closedResults.length
                            const x = i * slot + slot / 2
                            const y = 98 - ((tr.running_total - minRun) / (maxRun - minRun || 1)) * 84
                            return `${x.toFixed(1)},${y.toFixed(1)}`
                          })
                          .join(' ')}
                      />
                    )}
                  </svg>
                </div>
                <div dir="ltr" className="mt-1.5 flex justify-around gap-1 overflow-x-auto font-mono text-[10px] text-slate-400">
                  {closedResults.slice(-5).map((tr, i) => (
                    <span key={tr.id || i} className="whitespace-nowrap">
                      {tr.symbol}{' '}
                      <span className={tr.pnl >= 0 ? 'text-emerald-400' : 'text-rose-400'}>
                        {fmtUsdRaw(tr.pnl, true)}
                      </span>
                    </span>
                  ))}
                </div>
              </>
            )}
          </div>
        </div>

        {/* RIGHT COLUMN (Trade Blotter Table + Tabbed Trade Quality / Account Limits) */}
        <div className="flex flex-col gap-3 xl:col-span-3">
          {/* Trade Blotter */}
          <div className={`flex flex-1 flex-col p-3.5 ${cardCls}`}>
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-1.5">
                {renderTitle(t('جدول الصفقات', 'Trade blotter'))}
                <span
                  className="rounded px-1.5 py-0.5 font-mono text-[10px] font-bold"
                  style={{
                    backgroundColor: isTerminal ? '#2d261a' : '#2c2847',
                    color: accentColor,
                  }}
                >
                  {filteredTrades.length}
                </span>
              </div>
              <div className="flex items-center gap-1.5">
                <button
                  onClick={exportBlotterCsv}
                  disabled={filteredTrades.length === 0}
                  className="inline-flex items-center gap-1 rounded border border-[#2a344d] bg-[#141a28] px-2 py-0.5 text-[10px] text-emerald-300 hover:text-white disabled:opacity-40"
                  title={t('تصدير الصفقات المعروضة إلى CSV', 'Export visible trades to CSV')}
                >
                  <Download className="h-3 w-3" />
                  CSV
                </button>
                <button
                  onClick={() => setExpandedTape(true)}
                  className="inline-flex items-center gap-1 rounded border border-[#2a344d] bg-[#141a28] px-2 py-0.5 text-[10px] text-slate-300 hover:text-white"
                >
                  <Maximize2 className="h-3 w-3" />
                  {t('توسيع', 'Expand')}
                </button>
              </div>
            </div>

            {/* Search + All / Opened / Closed Filters */}
            <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 border-y border-white/5 py-2">
              <div className="relative flex-1 min-w-[105px]">
                <Search className="pointer-events-none absolute top-1/2 left-2 h-3 w-3 -translate-y-1/2 text-slate-500" />
                <input
                  ref={searchInputRef}
                  type="search"
                  value={symbolFilter}
                  onChange={(e) => setSymbolFilter(e.target.value)}
                  placeholder="Symbol   /"
                  dir="ltr"
                  className="w-full rounded border border-[#2a3242] bg-[#0b0e14] py-1 pr-2 pl-6 font-mono text-[11px] text-white placeholder:text-slate-500 focus:border-emerald-500 focus:outline-none"
                />
              </div>

              <div className="flex rounded border border-[#252d3f] bg-[#0c1017] p-0.5 text-[10px]">
                {(
                  [
                    { id: 'all', label: t('الكل', 'All') },
                    { id: 'opened', label: t('مفتوحة', 'Opened') },
                    { id: 'closed', label: t('مغلقة', 'Closed') },
                  ] as const
                ).map((f) => (
                  <button
                    key={f.id}
                    onClick={() => {
                      setBlotterFilter(f.id)
                      if (f.id === 'all' && symbolFilter) setSymbolFilter('')
                    }}
                    className={`rounded px-2 py-0.5 transition ${
                      blotterFilter === f.id ? activePillCls : 'text-slate-400 hover:text-white'
                    }`}
                  >
                    {f.label}
                  </button>
                ))}
              </div>
            </div>

            {/* Blotter Table */}
            <div className="mt-2 max-h-[380px] flex-1 overflow-auto" dir="ltr">
              <table className="w-full border-collapse text-[11px] tabular-nums">
                <thead className="sticky top-0 bg-[#111622] text-[10px] text-slate-400">
                  <tr className="border-b border-white/10">
                    <th className="py-1.5 text-left font-medium">Time</th>
                    <th className="py-1.5 text-left font-medium">Side</th>
                    <th className="py-1.5 text-left font-medium">Symbol</th>
                    <th className="py-1.5 text-right font-medium">Qty</th>
                    <th className="py-1.5 text-right font-medium">Price</th>
                    <th className="py-1.5 text-right font-medium">P&amp;L</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-white/5 font-mono">
                  {filteredTrades.length === 0 ? (
                    <tr>
                      <td colSpan={6} className="py-8 text-center font-sans text-xs text-slate-500">
                        {t('لا توجد صفقات مطابقة للفلتر.', 'No matching trades. Click All to reset.')}
                      </td>
                    </tr>
                  ) : (
                    filteredTrades.map((item) => (
                      <tr key={item.id} className="hover:bg-white/[0.04]">
                        <td className="py-1.5 text-slate-500">{item.time}</td>
                        <td className="py-1.5">
                          <span className={`text-[10px] ${badgeCls(item.tag)}`}>{shortSide(item.tag)}</span>
                        </td>
                        <td className="py-1.5 font-semibold text-white">{item.symbol}</td>
                        <td className="py-1.5 text-right text-slate-300">{item.quantity}</td>
                        <td className="py-1.5 text-right text-slate-300">${item.price.toLocaleString()}</td>
                        <td
                          className={`py-1.5 text-right font-semibold ${
                            item.realized_pnl === null
                              ? 'text-slate-500'
                              : item.realized_pnl >= 0
                              ? 'text-emerald-400'
                              : 'text-rose-400'
                          }`}
                        >
                          {item.realized_pnl !== null ? fmtUsdRaw(item.realized_pnl, true) : '—'}
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>

            <div className="mt-2 flex items-center justify-between border-t border-white/5 pt-2 text-[10px]">
              <span className="font-mono text-emerald-400">
                {filteredTrades.length} filled{symbolFilter ? ` · ${symbolFilter.toUpperCase()}` : ''}
              </span>
              <span className="text-slate-500">
                {data?.broker.active_mode.toUpperCase() || 'PAPER'} · {currency}
              </span>
            </div>
          </div>

          {/* Tabbed Trade Quality & Account Limits */}
          <div className={`p-3.5 tabular-nums ${cardCls}`}>
            <div className="flex items-center gap-1 border-b border-white/5 pb-2.5 text-[11px]">
              <button
                onClick={() => setMetricsTab('quality')}
                className={`rounded px-2.5 py-1 transition ${
                  metricsTab === 'quality' ? activePillCls : 'text-slate-400 hover:text-white'
                }`}
              >
                {t('جودة الصفقات', 'Trade quality')}
              </button>
              <button
                onClick={() => setMetricsTab('limits')}
                className={`rounded px-2.5 py-1 transition ${
                  metricsTab === 'limits' ? activePillCls : 'text-slate-400 hover:text-white'
                }`}
              >
                {t('حدود الحساب', 'Account limits')}
              </button>
            </div>

            {metricsTab === 'quality' ? (
              <div className="mt-2.5 space-y-1.5 text-[11px]">
                <div className="flex justify-between">
                  <span className="text-slate-400">{t('نسبة النجاح', 'Win rate')}</span>
                  <span className="font-mono font-semibold text-emerald-400">
                    {data?.trade_quality.win_rate_pct ?? 0}%
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">{t('معامل الربح', 'Profit factor')}</span>
                  <span className="font-mono text-slate-200">{data?.trade_quality.profit_factor ?? '—'}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">{t('القيمة المتوقعة', 'Expectancy')}</span>
                  <span
                    dir="ltr"
                    className={`font-mono font-medium ${
                      (data?.trade_quality.expectancy || 0) >= 0 ? 'text-emerald-400' : 'text-rose-400'
                    }`}
                  >
                    {data ? fmtMoney(data.trade_quality.expectancy, true) : fmtMoney(0)}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">{t('متوسط الربح', 'Avg win')}</span>
                  <span dir="ltr" className="font-mono text-emerald-400">
                    {data ? fmtMoney(data.trade_quality.avg_win, true) : fmtMoney(0)}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">{t('متوسط الخسارة', 'Avg loss')}</span>
                  <span dir="ltr" className="font-mono text-rose-400">
                    {data ? fmtMoney(data.trade_quality.avg_loss, true) : fmtMoney(0)}
                  </span>
                </div>
              </div>
            ) : (
              <div className="mt-2.5 space-y-1.5 text-[11px]">
                <div className="flex justify-between">
                  <span className="text-slate-400">{t('المخاطرة لكل صفقة', 'Risk per trade')}</span>
                  <span dir="ltr" className="font-mono text-emerald-300">
                    {data ? `${fmtMoney(data.risk_limits.risk_per_trade_usd)} (${data.risk_limits.risk_per_trade_pct}%)` : '—'}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">{t('أقصى حجم صفقة', 'Max trade size')}</span>
                  <span dir="ltr" className="font-mono text-slate-200">
                    {data ? fmtMoney(data.risk_limits.max_trade_size_usd) : '—'}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">{t('أقل أمر تداول', 'Smallest order')}</span>
                  <span dir="ltr" className="font-mono text-slate-200">
                    {data ? fmtMoney(data.risk_limits.min_order_usd) : fmtMoney(10)}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">{t('المراكز المفتوحة', 'Open positions')}</span>
                  <span className="font-mono text-slate-200">
                    {data?.account.open_positions_count ?? 0} / {data?.risk_limits.max_open_positions ?? 5}
                  </span>
                </div>
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Expanded Trade Blotter Modal */}
      {expandedTape && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
          <div className="max-h-[85vh] w-full max-w-4xl overflow-hidden rounded-2xl border border-[#2a344d] bg-[#0e131d] p-5">
            <div className="flex items-center justify-between border-b border-[#1d2536] pb-3">
              <h3 className="text-sm font-bold text-white">
                {t('السجل الكامل لجدول الصفقات', 'Full Trade Blotter')} ({filteredTrades.length})
              </h3>
              <div className="flex items-center gap-2">
                <a
                  href={api.getOrdersCsvUrl(brokerId)}
                  download={`trades_${brokerId}.csv`}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-500/35 bg-emerald-500/10 px-2.5 py-1 text-xs font-medium text-emerald-300 hover:bg-emerald-500/20"
                >
                  <Download className="h-3.5 w-3.5" />
                  {t('تصدير السجل الكامل CSV', 'Download Full CSV')}
                </a>
                <button
                  onClick={() => setExpandedTape(false)}
                  className="rounded p-1 text-slate-400 hover:bg-[#1b2234] hover:text-white"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>
            </div>
            <div className="mt-3 max-h-[68vh] overflow-auto" dir="ltr">
              <table className="w-full border-collapse font-mono text-xs tabular-nums">
                <thead className="sticky top-0 bg-[#0e131d] text-slate-400">
                  <tr className="border-b border-[#1d2536]">
                    <th className="py-2 text-left">Time</th>
                    <th className="py-2 text-left">Side</th>
                    <th className="py-2 text-left">Symbol</th>
                    <th className="py-2 text-right">Qty</th>
                    <th className="py-2 text-right">Price</th>
                    <th className="py-2 text-right">Status</th>
                    <th className="py-2 text-right">P&amp;L</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#171f30]">
                  {filteredTrades.map((item) => (
                    <tr key={item.id} className="hover:bg-white/[0.03]">
                      <td className="py-2 text-slate-400">{item.time}</td>
                      <td className="py-2">
                        <span className={badgeCls(item.tag)}>{item.tag}</span>
                      </td>
                      <td className="py-2 font-bold text-white">{item.symbol}</td>
                      <td className="py-2 text-right text-slate-200">{item.quantity}</td>
                      <td className="py-2 text-right text-slate-200">${item.price.toLocaleString()}</td>
                      <td className="py-2 text-right text-emerald-400/80">{item.status}</td>
                      <td
                        className={`py-2 text-right font-bold ${
                          item.realized_pnl === null
                            ? 'text-slate-500'
                            : item.realized_pnl >= 0
                            ? 'text-emerald-400'
                            : 'text-rose-400'
                        }`}
                      >
                        {item.realized_pnl !== null ? fmtUsdRaw(item.realized_pnl, true) : '—'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
