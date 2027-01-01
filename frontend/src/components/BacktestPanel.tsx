import React, { useState } from 'react'
import { AlertCircle, BarChart3, Download, Play, Sparkles, X } from 'lucide-react'
import { BacktestResponse, OptimizeResultRow, StrategyInfo, api } from '../api/client'
import { downloadCsv } from '../utils/csv'
import { CurrencyCode, formatMoney } from '../utils/currency'
import { formatUserError } from '../utils/errors'
import { usePersistedState } from '../utils/usePersistedState'
import { DeskTheme } from './CommandCenter'

interface Props {
  strategies: StrategyInfo[]
  lang: 'ar' | 'en'
  theme: DeskTheme
  currency: CurrencyCode
}

export const BacktestPanel: React.FC<Props> = ({ strategies, lang, theme, currency }) => {
  const [brokerId, setBrokerId] = usePersistedState('mbtb_bt_broker', 'binance')
  const [strategyId, setStrategyId] = usePersistedState('mbtb_bt_strategy', 'ema_crossover')
  const [symbol, setSymbol] = usePersistedState('mbtb_bt_symbol', 'BTCUSDT')
  const [interval, setInterval] = usePersistedState('mbtb_bt_interval', '1h')
  const [limit, setLimit] = usePersistedState('mbtb_bt_limit', 250)
  const [capital, setCapital] = usePersistedState('mbtb_bt_capital', 10000)
  const [riskPct, setRiskPct] = usePersistedState('mbtb_bt_risk', 1.5)
  const [loading, setLoading] = useState(false)
  const [optimizing, setOptimizing] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [data, setData] = usePersistedState<BacktestResponse | null>('mbtb_bt_last_result', null)
  const [optResults, setOptResults] = useState<OptimizeResultRow[]>([])

  const t = (ar: string, en: string) => (lang === 'ar' ? ar : en)
  const isTerminal = theme === 'terminal'
  const cardCls = isTerminal
    ? 'rounded border border-[#2f3337] bg-[#141719]'
    : 'rounded-xl border border-[#232b3e] bg-[#111622]'

  const runWithParams = async (customParams?: Record<string, number>) => {
    setLoading(true)
    setError(null)
    try {
      const res = await api.runBacktest({
        broker_id: brokerId,
        strategy_id: strategyId,
        symbol,
        interval,
        limit,
        initial_capital: capital,
        risk_per_trade_pct: riskPct,
        params: customParams,
      })
      setData(res)
    } catch (err) {
      setError(formatUserError(err, lang))
    } finally {
      setLoading(false)
    }
  }

  const run = async (e: React.FormEvent) => {
    e.preventDefault()
    await runWithParams()
  }

  const runOptimize = async () => {
    setOptimizing(true)
    setError(null)
    try {
      const res = await api.optimizeBacktest({
        broker_id: brokerId,
        strategy_id: strategyId,
        symbol,
        interval,
        limit,
        initial_capital: capital,
        risk_per_trade_pct: riskPct,
      })
      setOptResults(res.top_results)
    } catch (err) {
      setError(formatUserError(err, lang))
    } finally {
      setOptimizing(false)
    }
  }

  const exportTradesCsv = () => {
    if (!data) return
    downloadCsv(
      `backtest_trades_${data.result.strategy_id}_${data.result.symbol}_${data.result.interval}.csv`,
      [
        'Side',
        'Entry Time',
        'Exit Time',
        'Entry Price',
        'Exit Price',
        'Quantity',
        'Gross PnL',
        'Fees',
        'Net PnL',
        'Exit Reason',
      ],
      data.result.trades.map((tr) => [
        tr.side,
        new Date(tr.entry_time).toISOString(),
        new Date(tr.exit_time).toISOString(),
        tr.entry_price,
        tr.exit_price,
        tr.quantity,
        tr.gross_pnl,
        tr.fees,
        tr.net_pnl,
        tr.exit_reason,
      ])
    )
  }

  const exportComparisonCsv = () => {
    if (!data) return
    downloadCsv(
      `backtest_comparison_${data.result.strategy_id}_${data.result.symbol}.csv`,
      [
        'Broker',
        'Supports Short',
        'Taker Fee %',
        'Spread (bps)',
        'Total Fees',
        'Total Trades',
        'Win Rate %',
        'Max Drawdown %',
        'Sharpe Ratio',
        'Final Equity',
        'Net Profit',
        'Return %',
      ],
      data.comparison.map((row) => [
        row.broker_name,
        row.supports_short,
        row.taker_fee_pct,
        row.spread_bps,
        row.total_fees,
        row.total_trades,
        row.win_rate_pct,
        row.max_drawdown_pct,
        row.sharpe_ratio,
        row.final_equity,
        row.net_profit,
        row.return_pct,
      ])
    )
  }

  const eqPath = (() => {
    const curve = data?.result.equity_curve || []
    if (curve.length < 2) return ''
    const vals = curve.map((p) => p.equity)
    const min = Math.min(...vals)
    const max = Math.max(...vals)
    const span = max - min || 1
    return vals
      .map((v, i) => {
        const x = (i / (vals.length - 1)) * 640
        const y = 160 - ((v - min) / span) * 140
        return `${i === 0 ? 'M' : 'L'}${x.toFixed(1)},${y.toFixed(1)}`
      })
      .join(' ')
  })()

  return (
    <div className="space-y-6">
      <form
        onSubmit={run}
        className={`grid grid-cols-2 gap-3 p-5 md:grid-cols-6 ${cardCls}`}
      >
        <div>
          <label className="text-xs text-slate-400">{t('الاستراتيجية', 'Strategy')}</label>
          <select
            value={strategyId}
            onChange={(e) => setStrategyId(e.target.value)}
            className="mt-1 w-full rounded-lg border border-[#2a344d] bg-[#0b0e14] px-2.5 py-2 text-xs text-white"
          >
            {strategies.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label className="text-xs text-slate-400">{t('الوسيط الأساسي', 'Primary Broker')}</label>
          <select
            value={brokerId}
            onChange={(e) => setBrokerId(e.target.value)}
            className="mt-1 w-full rounded-lg border border-[#2a344d] bg-[#0b0e14] px-2.5 py-2 text-xs text-white"
          >
            <option value="binance">Binance Spot</option>
            <option value="exness">Exness CFD</option>
            <option value="capital">Capital.com CFD</option>
            <option value="paper">Paper Engine</option>
          </select>
        </div>

        <div>
          <label className="text-xs text-slate-400">{t('الزوج / الأصل', 'Symbol')}</label>
          <select
            value={symbol}
            onChange={(e) => setSymbol(e.target.value)}
            className="mt-1 w-full rounded-lg border border-[#2a344d] bg-[#0b0e14] px-2.5 py-2 font-mono text-xs text-white"
          >
            <option value="BTCUSDT">BTCUSDT</option>
            <option value="ETHUSDT">ETHUSDT</option>
            <option value="SOLUSDT">SOLUSDT</option>
            <option value="XAUUSD">XAUUSD</option>
            <option value="EURUSD">EURUSD</option>
          </select>
        </div>

        <div>
          <label className="text-xs text-slate-400">{t('الإطار والشموع', 'Interval / Bars')}</label>
          <div className="mt-1 flex gap-1.5">
            <select
              value={interval}
              onChange={(e) => setInterval(e.target.value)}
              className="w-1/2 rounded-lg border border-[#2a344d] bg-[#0b0e14] px-2 py-2 font-mono text-xs text-white"
            >
              <option value="15m">15m</option>
              <option value="1h">1h</option>
              <option value="4h">4h</option>
              <option value="1d">1d</option>
            </select>
            <input
              type="number"
              min={80}
              max={1000}
              value={limit}
              onChange={(e) => setLimit(Number(e.target.value))}
              className="w-1/2 rounded-lg border border-[#2a344d] bg-[#0b0e14] px-2 py-2 font-mono text-xs text-white"
            />
          </div>
        </div>

        <div>
          <label className="text-xs text-slate-400">{t('رأس المال / المخاطرة%', 'Capital / Risk%')}</label>
          <div className="mt-1 flex gap-1.5">
            <input
              type="number"
              value={capital}
              onChange={(e) => setCapital(Number(e.target.value))}
              className="w-2/3 rounded-lg border border-[#2a344d] bg-[#0b0e14] px-2 py-2 font-mono text-xs text-white"
            />
            <input
              type="number"
              step="0.5"
              value={riskPct}
              onChange={(e) => setRiskPct(Number(e.target.value))}
              className="w-1/3 rounded-lg border border-[#2a344d] bg-[#0b0e14] px-2 py-2 font-mono text-xs text-white"
            />
          </div>
        </div>

        <div className="flex items-end gap-1.5">
          <button
            type="submit"
            disabled={loading}
            className={`flex flex-1 items-center justify-center gap-1.5 rounded-lg py-2 text-xs font-bold transition ${
              isTerminal
                ? 'bg-[#ffbd59] text-[#151515] hover:bg-[#ffca75]'
                : 'bg-emerald-500 text-slate-950 hover:bg-emerald-400'
            }`}
          >
            <Play className="h-3.5 w-3.5" />
            {loading ? '...' : t('اختبار', 'Run')}
          </button>
          <button
            type="button"
            disabled={optimizing}
            onClick={() => void runOptimize()}
            className="inline-flex items-center justify-center gap-1 rounded-lg border border-[#2a344d] bg-[#171d2c] px-2.5 py-2 text-xs font-medium text-amber-300 hover:border-amber-400/50"
            title={t('تحسين المعاملات تلقائياً (Grid Search)', 'Auto-optimize parameters (Grid Search)')}
          >
            <Sparkles className="h-3.5 w-3.5" />
            {optimizing ? '...' : t('تحسين', 'Opt')}
          </button>
        </div>
      </form>

      {optResults.length > 0 && (
        <div className={`p-5 ${cardCls}`}>
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-white">
              {t('أفضل معاملات الاستراتيجية (Parameter Grid Search)', 'Top Strategy Parameter Sets (Grid Search)')}
            </h3>
            <button onClick={() => setOptResults([])} className="text-xs text-slate-400 hover:text-white">
              <X className="h-4 w-4" />
            </button>
          </div>
          <div className="mt-3 overflow-x-auto">
            <table className="w-full text-xs tabular-nums">
              <thead className="border-b border-white/10 text-slate-400">
                <tr>
                  <th className="py-2 text-start">{t('المعاملات', 'Parameters')}</th>
                  <th className="py-2 text-end">{t('العائد %', 'Return %')}</th>
                  <th className="py-2 text-end">Sharpe</th>
                  <th className="py-2 text-end">{t('النجاح %', 'Win %')}</th>
                  <th className="py-2 text-end">Max DD</th>
                  <th className="py-2 text-end">{t('الصفقات', 'Trades')}</th>
                  <th className="py-2 text-end"></th>
                </tr>
              </thead>
              <tbody className="divide-y divide-white/5 font-mono">
                {optResults.map((row, i) => (
                  <tr key={i}>
                    <td className="py-2 text-[11px] text-slate-300">
                      {Object.entries(row.params)
                        .map(([k, v]) => `${k}=${v}`)
                        .join(', ')}
                    </td>
                    <td
                      dir="ltr"
                      className={`py-2 text-end font-semibold ${
                        row.return_pct >= 0 ? 'text-emerald-400' : 'text-rose-400'
                      }`}
                    >
                      {row.return_pct >= 0 ? '+' : ''}
                      {row.return_pct}%
                    </td>
                    <td className="py-2 text-end text-slate-200">{row.sharpe_ratio}</td>
                    <td className="py-2 text-end text-slate-200">{row.win_rate_pct}%</td>
                    <td className="py-2 text-end text-amber-300">{row.max_drawdown_pct}%</td>
                    <td className="py-2 text-end text-slate-200">{row.total_trades}</td>
                    <td className="py-2 text-end">
                      <button
                        onClick={() => void runWithParams(row.params)}
                        className="rounded bg-emerald-500/15 px-2 py-1 font-sans text-[11px] text-emerald-300 hover:bg-emerald-500/25"
                      >
                        {t('تطبيق', 'Apply')}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {error && (
        <div className="flex items-start justify-between gap-3 rounded-lg border border-rose-500/35 bg-rose-500/10 px-4 py-3 text-xs leading-relaxed text-rose-100">
          <div className="flex items-start gap-2.5">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
            <span>{error}</span>
          </div>
          <button
            onClick={() => setError(null)}
            className="rounded p-0.5 text-rose-300 hover:bg-rose-500/20 hover:text-white"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {!data ? (
        <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-[#2a344d] bg-[#111622]/60 py-16 text-center">
          <BarChart3 className="h-10 w-10 text-slate-500" />
          <p className="mt-3 text-sm text-slate-300">
            {t(
              'شغّل الاختبار التاريخي لمقارنة أداء نفس الاستراتيجية بعد العمولات والسبريد على Binance و Exness و Capital.com.',
              'Run a backtest to compare net PnL after fees & spreads across Binance, Exness, and Capital.com.'
            )}
          </p>
        </div>
      ) : (
        <>
          {/* KPI Strip */}
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
            {[
              {
                label: t('الرصيد النهائي', 'Final Equity'),
                value: formatMoney(data.result.final_equity, currency),
                tone: data.result.net_profit >= 0 ? 'text-emerald-400' : 'text-rose-400',
              },
              {
                label: t('العائد الصافي', 'Net Return'),
                value: `${data.result.return_pct >= 0 ? '+' : ''}${data.result.return_pct}%`,
                tone: data.result.return_pct >= 0 ? 'text-emerald-400' : 'text-rose-400',
              },
              { label: t('نسبة النجاح', 'Win Rate'), value: `${data.result.win_rate_pct}%`, tone: 'text-white' },
              { label: t('أقصى تراجع', 'Max Drawdown'), value: `${data.result.max_drawdown_pct}%`, tone: 'text-amber-300' },
              { label: t('إجمالي العمولات', 'Total Fees'), value: formatMoney(data.result.total_fees, currency), tone: 'text-slate-200' },
              { label: t('عدد الصفقات', 'Trades'), value: String(data.result.total_trades), tone: 'text-slate-200' },
            ].map((kpi) => (
              <div key={kpi.label} className={`p-4 tabular-nums ${cardCls}`}>
                <div className="text-[11px] text-slate-400">{kpi.label}</div>
                <div dir="ltr" className={`mt-1 font-mono text-lg font-semibold ${kpi.tone}`}>{kpi.value}</div>
              </div>
            ))}
          </div>

          {/* Equity Curve + CSV Export Bar */}
          <div className={`p-5 ${cardCls}`}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-sm font-semibold text-white">
                {t('منحنى نمو رأس المال (Equity Curve)', 'Equity Curve')}
              </h3>
              <div className="flex flex-wrap items-center gap-2">
                <button
                  onClick={exportTradesCsv}
                  disabled={data.result.trades.length === 0}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-500/35 bg-emerald-500/10 px-2.5 py-1 text-xs font-medium text-emerald-300 hover:bg-emerald-500/20 disabled:opacity-40"
                >
                  <Download className="h-3.5 w-3.5" />
                  {t('تصدير الصفقات CSV', 'Trades CSV')} ({data.result.trades.length})
                </button>
                <button
                  onClick={exportComparisonCsv}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-[#2a344d] bg-[#171d2c] px-2.5 py-1 text-xs font-medium text-slate-200 hover:text-white"
                >
                  <Download className="h-3.5 w-3.5" />
                  {t('تصدير المقارنة CSV', 'Comparison CSV')}
                </button>
                <a
                  href={api.getBacktestHistoryCsvUrl()}
                  download="backtest_history.csv"
                  className="inline-flex items-center gap-1.5 rounded-lg border border-[#2a344d] bg-[#171d2c] px-2.5 py-1 text-xs font-medium text-slate-300 hover:text-white"
                >
                  <Download className="h-3.5 w-3.5" />
                  {t('كل السجل CSV', 'History CSV')}
                </a>
              </div>
            </div>
            <div className="mt-3 h-44 w-full" dir="ltr">
              <svg direction="ltr" viewBox="0 0 640 170" className="h-full w-full">
                <path
                  d={eqPath}
                  fill="none"
                  stroke={data.result.net_profit >= 0 ? '#10b981' : '#f43f5e'}
                  strokeWidth="2.2"
                />
              </svg>
            </div>
          </div>

          {/* Multi-Broker Comparison Table */}
          <div className={`p-5 ${cardCls}`}>
            <h3 className="text-sm font-semibold text-white">
              {t('مقارنة نفس الاستراتيجية على المنصات الثلاث (بعد التكاليف)', 'Multi-Broker Execution Comparison (Net of Costs)')}
            </h3>
            <div className="mt-3 overflow-x-auto">
              <table className="w-full text-xs tabular-nums">
                <thead className="border-b border-[#232b3e] text-slate-400">
                  <tr>
                    <th className="py-2 text-start">{t('المنصة', 'Broker')}</th>
                    <th className="py-2 text-center">Short</th>
                    <th className="py-2 text-end">{t('العمولة', 'Fee %')}</th>
                    <th className="py-2 text-end">{t('السبريد', 'Spread')}</th>
                    <th className="py-2 text-end">{t('إجمالي التكاليف', 'Total Fees')}</th>
                    <th className="py-2 text-end">{t('الصفقات', 'Trades')}</th>
                    <th className="py-2 text-end">{t('صافي الربح', 'Net PnL')}</th>
                    <th className="py-2 text-end">{t('العائد %', 'Return %')}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#1b2234] font-mono">
                  {data.comparison.map((row) => (
                    <tr key={row.broker_id}>
                      <td className="py-2.5 font-sans font-medium text-white">{row.broker_name}</td>
                      <td className="py-2.5 text-center font-sans text-slate-300">
                        {row.supports_short ? '✅' : 'Spot'}
                      </td>
                      <td className="py-2.5 text-end text-slate-300">{row.taker_fee_pct}%</td>
                      <td className="py-2.5 text-end text-slate-300">{row.spread_bps} bps</td>
                      <td className="py-2.5 text-end text-amber-300">{formatMoney(row.total_fees, currency)}</td>
                      <td className="py-2.5 text-end text-slate-200">{row.total_trades}</td>
                      <td
                        dir="ltr"
                        className={`py-2.5 text-end font-semibold ${
                          row.net_profit >= 0 ? 'text-emerald-400' : 'text-rose-400'
                        }`}
                      >
                        {formatMoney(row.net_profit, currency, { signed: true })}
                      </td>
                      <td
                        className={`py-2.5 text-end font-semibold ${
                          row.return_pct >= 0 ? 'text-emerald-400' : 'text-rose-400'
                        }`}
                      >
                        {row.return_pct >= 0 ? '+' : ''}
                        {row.return_pct}%
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}
    </div>
  )
}
