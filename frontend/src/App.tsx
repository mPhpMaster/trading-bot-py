import React, { useCallback, useEffect, useRef, useState } from 'react'
import {
  Activity,
  BarChart3,
  BookOpen,
  Calculator,
  Coins,
  Globe,
  Layers,
  LayoutDashboard,
  OctagonAlert,
  Palette,
  Play,
  Radio,
  SlidersHorizontal,
  X,
} from 'lucide-react'
import { BrokerInfo, CommandCenterOverview, StrategyInfo, api } from './api/client'
import { CurrencyCode, formatMoney } from './utils/currency'
import { formatUserError } from './utils/errors'
import { CommandCenter, DeskTheme } from './components/CommandCenter'
import { BrokerCards } from './components/BrokerCards'
import { TradingTerminal } from './components/TradingTerminal'
import { BacktestPanel } from './components/BacktestPanel'
import { CostCalculator } from './components/CostCalculator'
import { SettingsModal } from './components/SettingsModal'
import { AppTab, TutorialOverlay } from './components/TutorialOverlay'
import { usePersistedState } from './utils/usePersistedState'

type Tab = AppTab

const VALID_TABS: Tab[] = ['command', 'brokers', 'terminal', 'backtest', 'costs']

function readTabFromUrl(): Tab {
  const segment = window.location.pathname.replace(/^\/+|\/+$/g, '').toLowerCase() as Tab
  if (VALID_TABS.includes(segment)) return segment
  const hash = window.location.hash.replace(/^#\/?/, '').toLowerCase() as Tab
  if (VALID_TABS.includes(hash)) return hash
  return 'command'
}

export default function App() {
  const [tab, setTabState] = useState<Tab>(() => readTabFromUrl())
  const [lang, setLang] = usePersistedState<'ar' | 'en'>('mbtb_lang', 'ar')
  const [theme, setTheme] = usePersistedState<DeskTheme>('mbtb_cc_theme_v2', 'desk')
  const [currency, setCurrency] = usePersistedState<CurrencyCode>('mbtb_cc_currency_v2', 'USD')
  const [activeBroker, setActiveBroker] = usePersistedState<string>('mbtb_cc_broker', 'paper')
  const [timeframe, setTimeframe] = usePersistedState<'1D' | '1W' | '1M'>('mbtb_cc_timeframe', '1D')
  const [activityWindow, setActivityWindow] = usePersistedState<'30m' | '3h' | 'Day'>(
    'mbtb_cc_activity',
    '30m'
  )

  const [brokers, setBrokers] = useState<BrokerInfo[]>([])
  const [configExport, setConfigExport] = useState<Record<string, unknown>>({})
  const [strategies, setStrategies] = useState<StrategyInfo[]>([])
  const [overview, setOverview] = useState<CommandCenterOverview | null>(null)
  const [apiOnline, setApiOnline] = useState(true)
  const [clock, setClock] = useState<string>(() => new Date().toLocaleTimeString([], { hour12: false }))
  const [confirmStopOpen, setConfirmStopOpen] = useState(false)
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [masterBusy, setMasterBusy] = useState(false)
  const [toast, setToast] = useState<{ tone: 'ok' | 'warn' | 'err'; text: string } | null>(null)
  const [showTutorial, setShowTutorial] = useState<boolean>(() => {
    return localStorage.getItem('mbtb_tutorial_seen') !== '1'
  })

  const overviewInFlight = useRef(false)
  const isTerminal = theme === 'terminal'

  const setTab = (nextTab: Tab) => {
    setTabState(nextTab)
    const nextPath = `/${nextTab}`
    if (window.location.pathname !== nextPath) {
      window.history.pushState({ tab: nextTab }, '', nextPath)
    }
  }

  useEffect(() => {
    const initialPath = `/${tab}`
    if (window.location.pathname === '/' || window.location.pathname !== initialPath) {
      window.history.replaceState({ tab }, '', initialPath)
    }
    const onPopState = () => {
      setTabState(readTabFromUrl())
    }
    window.addEventListener('popstate', onPopState)
    return () => window.removeEventListener('popstate', onPopState)
  }, [])

  const t = (ar: string, en: string) => (lang === 'ar' ? ar : en)

  const refreshBrokers = useCallback(async () => {
    try {
      const [bRes, sRes] = await Promise.all([api.getBrokers(), api.getStrategies()])
      setBrokers(bRes.brokers)
      setConfigExport(bRes.config_export)
      setStrategies(sRes.strategies)
      setApiOnline(true)
    } catch {
      setApiOnline(false)
    }
  }, [])

  const refreshOverview = useCallback(async () => {
    if (overviewInFlight.current) return
    overviewInFlight.current = true
    try {
      const res = await api.getCommandCenterOverview(activeBroker, timeframe, activityWindow)
      setOverview(res)
      setApiOnline(true)
    } catch {
      // Keep previous telemetry visible if a transient error occurs
    } finally {
      overviewInFlight.current = false
    }
  }, [activeBroker, timeframe, activityWindow])

  useEffect(() => {
    document.documentElement.dir = lang === 'ar' ? 'rtl' : 'ltr'
    document.documentElement.lang = lang
  }, [lang])

  useEffect(() => {
    document.documentElement.dataset.theme = theme
    document.body.style.backgroundColor = isTerminal ? '#0b0d0e' : '#0b0e14'
  }, [theme, isTerminal])

  useEffect(() => {
    void refreshBrokers()
    const timer = window.setInterval(() => {
      if (document.visibilityState === 'visible') {
        void refreshBrokers()
      }
    }, 10000)
    return () => window.clearInterval(timer)
  }, [refreshBrokers])

  useEffect(() => {
    void refreshOverview()
    const timer = window.setInterval(() => {
      if (document.visibilityState === 'visible') {
        void refreshOverview()
      }
    }, 3000)
    return () => window.clearInterval(timer)
  }, [refreshOverview])

  useEffect(() => {
    const clockTimer = window.setInterval(() => {
      setClock(new Date().toLocaleTimeString([], { hour12: false }))
    }, 1000)
    const onEsc = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setConfirmStopOpen(false)
    }
    window.addEventListener('keydown', onEsc)
    return () => {
      window.clearInterval(clockTimer)
      window.removeEventListener('keydown', onEsc)
    }
  }, [])

  const showToast = (tone: 'ok' | 'warn' | 'err', text: string) => {
    setToast({ tone, text })
    window.setTimeout(() => {
      setToast((curr) => (curr?.text === text ? null : curr))
    }, 4500)
  }

  const executeStartAll = async () => {
    setMasterBusy(true)
    try {
      const res = await api.startAllBots(activeBroker, '15m')
      await refreshOverview()
      showToast(
        'ok',
        t(
          `تم تشغيل ${res.started_count} استراتيجيات آلية بنجاح على ${activeBroker.toUpperCase()}.`,
          `Started ${res.started_count} automated strategies on ${activeBroker.toUpperCase()}.`
        )
      )
    } catch (err) {
      showToast('err', formatUserError(err, lang))
    } finally {
      setMasterBusy(false)
    }
  }

  const executeEmergencyStop = async () => {
    setMasterBusy(true)
    try {
      const res = await api.emergencyStop()
      setConfirmStopOpen(false)
      await refreshOverview()
      showToast(
        'warn',
        res.stopped_count > 0
          ? t(
              `تم إيقاف ${res.stopped_count} استراتيجية آلية بنجاح. المراكز المفتوحة لم تُغلق.`,
              `Stopped ${res.stopped_count} automated strategies. Open positions remain open.`
            )
          : t('لا توجد استراتيجيات تعمل حالياً — البوت متوقف بالفعل.', 'No active strategies were running.')
      )
    } catch (err) {
      showToast('err', formatUserError(err, lang))
    } finally {
      setMasterBusy(false)
    }
  }

  const fmtCurrencySigned = (n: number) => formatMoney(n, currency, { signed: true })

  const navItems: { id: Tab; label: string; icon: React.ReactNode }[] = [
    { id: 'command', label: t('غرفة القيادة', 'Command'), icon: <LayoutDashboard className="h-4 w-4" /> },
    { id: 'brokers', label: t('إدارة المنصات', 'Brokers'), icon: <Layers className="h-4 w-4" /> },
    { id: 'terminal', label: t('التداول والـ Bot', 'Terminal & Bot'), icon: <Activity className="h-4 w-4" /> },
    { id: 'backtest', label: t('الاختبار التاريخي', 'Backtesting'), icon: <BarChart3 className="h-4 w-4" /> },
    { id: 'costs', label: t('حاسبة التكاليف', 'Cost Calc'), icon: <Calculator className="h-4 w-4" /> },
  ]

  const tradesPct = overview?.account.trades_pct ?? 0
  const accentColor = isTerminal ? '#ffbd59' : '#a69aff'
  const activeAgentCount = overview?.activity.active_agents ?? 0
  const isAnyBotRunning = Boolean(overview?.bot_running || activeAgentCount > 0)

  return (
    <div
      className={`min-h-screen text-slate-100 transition-colors ${
        isTerminal ? 'bg-[#0b0d0e]' : 'bg-[#0b0e14]'
      }`}
    >
      <header
        className={`sticky top-0 z-30 border-b backdrop-blur ${
          isTerminal
            ? 'border-[#2f3337] bg-[#15181b]/95'
            : 'border-[#1e2538] bg-[#0b0e14]/95'
        }`}
      >
        {/* Row 1: Primary Navigation + Global Controls */}
        <div className="mx-auto flex max-w-[1440px] flex-wrap items-center justify-between gap-3 px-4 py-2.5">
          <div className="flex items-center gap-2.5">
            <div
              className={`flex h-8 w-8 items-center justify-center rounded-lg ${
                isTerminal
                  ? 'bg-[#ffbd59] text-[#141414]'
                  : 'bg-emerald-500/15 text-emerald-400 ring-1 ring-emerald-500/30'
              }`}
            >
              <Activity className="h-4 w-4" />
            </div>
            <div>
              <h1 className="text-sm font-bold tracking-tight text-white">
                Multi-Broker Trading Bot
              </h1>
              <p className="text-[10px] text-slate-400">
                Binance · Exness · Capital.com · Paper
              </p>
            </div>
          </div>

          <nav
            className={`flex items-center gap-1 rounded-lg border p-1 ${
              isTerminal ? 'border-[#2f3337] bg-[#0f1113]' : 'border-[#232b3e] bg-[#111622]'
            }`}
          >
            {navItems.map((item) => (
              <button
                key={item.id}
                onClick={() => setTab(item.id)}
                className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition ${
                  tab === item.id
                    ? isTerminal
                      ? 'bg-[#ffbd59] font-bold text-[#151515]'
                      : 'bg-emerald-500 font-semibold text-slate-950'
                    : 'text-slate-400 hover:text-white'
                }`}
              >
                {item.icon}
                {item.label}
              </button>
            ))}
          </nav>

          <div className="flex flex-wrap items-center gap-2">
            {/* Global Desk / Terminal Theme Toggle */}
            <div
              className={`inline-flex items-center gap-1 rounded-lg border p-0.5 text-[11px] ${
                isTerminal ? 'border-[#2f3337] bg-[#0f1113]' : 'border-[#232b3e] bg-[#111622]'
              }`}
            >
              <Palette className="mx-1 h-3.5 w-3.5 text-slate-400" />
              <button
                onClick={() => setTheme('desk')}
                className={`rounded px-2 py-1 transition ${
                  theme === 'desk' ? 'bg-[#343052] font-semibold text-[#cec5ff]' : 'text-slate-400 hover:text-white'
                }`}
              >
                Desk
              </button>
              <button
                onClick={() => setTheme('terminal')}
                className={`rounded px-2 py-1 transition ${
                  theme === 'terminal' ? 'bg-[#ffbd59] font-bold text-[#151515]' : 'text-slate-400 hover:text-white'
                }`}
              >
                Terminal
              </button>
            </div>

            {/* Global Display Currency Selector (Visible on ALL pages) */}
            <div
              className={`inline-flex items-center gap-1 rounded-lg border px-2 py-1 text-[11px] ${
                isTerminal ? 'border-[#2f3337] bg-[#1b1f22]' : 'border-[#2a344d] bg-[#111622]'
              }`}
              title={t('عملة العرض العامة لجميع الصفحات', 'Global display currency across all pages')}
            >
              <Coins className="h-3.5 w-3.5 text-amber-300" />
              <select
                value={currency}
                onChange={(e) => setCurrency(e.target.value as CurrencyCode)}
                aria-label="Global display currency"
                className="bg-transparent font-mono text-[11px] font-semibold text-white focus:outline-none"
              >
                <option value="USD" className="bg-[#111622] text-white">USD</option>
                <option value="SAR" className="bg-[#111622] text-white">SAR</option>
                <option value="EUR" className="bg-[#111622] text-white">EUR</option>
              </select>
            </div>

            <button
              onClick={() => setSettingsOpen(true)}
              className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium text-slate-200 transition hover:text-white ${
                isTerminal ? 'border-[#2f3337] bg-[#1b1f22] hover:border-[#ffbd59]' : 'border-[#2a344d] bg-[#111622] hover:border-slate-500'
              }`}
              title={t('إعدادات المخاطر والتنبيهات', 'Risk & Alert Settings')}
            >
              <SlidersHorizontal className="h-3.5 w-3.5" />
              {t('الإعدادات', 'Settings')}
            </button>

            <button
              onClick={() => setShowTutorial(true)}
              className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium transition ${
                isTerminal
                  ? 'border-[#5a482b] bg-[#2a2216] text-[#ffbd59] hover:bg-[#3a2e1d]'
                  : 'border-emerald-500/35 bg-emerald-500/10 text-emerald-300 hover:bg-emerald-500/20'
              }`}
            >
              <BookOpen className="h-3.5 w-3.5" />
              {t('دليل الاستخدام', 'Tutorial')}
            </button>

            <button
              onClick={() => setLang(lang === 'ar' ? 'en' : 'ar')}
              className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1.5 text-xs text-slate-300 hover:text-white ${
                isTerminal ? 'border-[#2f3337] bg-[#1b1f22]' : 'border-[#2a344d] bg-[#111622]'
              }`}
            >
              <Globe className="h-3.5 w-3.5" />
              {lang === 'ar' ? 'EN' : 'عربي'}
            </button>

            {isAnyBotRunning ? (
              <button
                onClick={() => setConfirmStopOpen(true)}
                disabled={masterBusy}
                className="inline-flex items-center gap-1.5 rounded-lg border border-rose-500/60 bg-rose-600 px-3 py-1.5 text-xs font-bold tracking-wider text-white shadow-sm shadow-rose-900/50 transition hover:bg-rose-500 disabled:opacity-60"
                title={t('إيقاف جميع الاستراتيجيات النشطة', 'Stop all active automated strategies')}
              >
                <span className="h-2 w-2 animate-pulse rounded-full bg-white" />
                <OctagonAlert className="h-3.5 w-3.5" />
                {t(`إيقاف (${activeAgentCount})`, `STOP (${activeAgentCount})`)}
              </button>
            ) : (
              <button
                onClick={() => void executeStartAll()}
                disabled={masterBusy}
                className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-500 px-3 py-1.5 text-xs font-bold tracking-wide text-slate-950 shadow-sm shadow-emerald-900/40 transition hover:bg-emerald-400 disabled:opacity-60"
                title={t('تشغيل جميع الاستراتيجيات الآلية للوسيط النشط', 'Start automated strategies on active broker')}
              >
                <Play className="h-3.5 w-3.5 fill-current" />
                {masterBusy ? '...' : t('تشغيل الكل', 'START ALL')}
              </button>
            )}
          </div>
        </div>

        {/* Row 2: Global Live Telemetry Ribbon (Visible across ALL pages) */}
        <div
          className={`border-t ${
            isTerminal ? 'border-[#262a2e] bg-[#101214]' : 'border-[#192032] bg-[#0e131d]'
          }`}
        >
          <div className="mx-auto flex max-w-[1440px] flex-wrap items-center justify-between gap-3 px-4 py-1.5 text-[11px] tabular-nums">
            <div className="flex flex-wrap items-center gap-2.5">
              <select
                value={activeBroker}
                onChange={(e) => setActiveBroker(e.target.value)}
                aria-label="Global Active Broker"
                className={`rounded border px-2 py-0.5 text-[11px] font-semibold text-white ${
                  isTerminal ? 'border-[#33383d] bg-[#191d20]' : 'border-[#2a344d] bg-[#141a28]'
                }`}
              >
                <option value="paper">Paper Engine</option>
                <option value="binance">Binance</option>
                <option value="binance_futures">Binance Futures</option>
                <option value="exness">Exness</option>
                <option value="capital">Capital.com</option>
              </select>

              <span
                className={`inline-flex items-center gap-1.5 rounded border px-2 py-0.5 text-[11px] font-medium ${
                  apiOnline && overview?.broker.connected
                    ? 'border-emerald-500/25 bg-emerald-500/10 text-emerald-300'
                    : apiOnline
                    ? 'border-amber-500/25 bg-amber-500/10 text-amber-300'
                    : 'border-rose-500/30 bg-rose-500/10 text-rose-300'
                }`}
              >
                <Radio className={`h-3 w-3 ${apiOnline ? 'animate-pulse' : ''}`} />
                {!apiOnline
                  ? t('الخادم غير متصل', 'API Offline')
                  : overview?.broker.connected
                  ? t('متصل بالبوابة', 'Gateway connected')
                  : t('الوسيط غير متصل', 'Broker disconnected')}
              </span>

              <span className="font-mono text-slate-400">{clock}</span>
            </div>

            <div className="flex flex-wrap items-center gap-4">
              <div className="flex items-center gap-1.5">
                <span className="text-slate-500">{t('الوضع', 'Mode')}</span>
                <span className="font-mono font-semibold uppercase text-slate-200">
                  {overview?.broker.active_mode || 'PAPER'}
                </span>
              </div>

              <div className="flex items-center gap-1.5">
                <span className="text-slate-500">{t('نسبة النجاح', 'Win rate')}</span>
                <span className="font-mono font-semibold text-white">
                  {overview
                    ? `${overview.trade_quality.win_rate_pct}% (${overview.trade_quality.total_closed})`
                    : '—'}
                </span>
              </div>

              <div className="flex items-center gap-1.5">
                <span className="text-slate-500">{t('الربح المحقق', 'Realized')}</span>
                <span
                  dir="ltr"
                  className={`font-mono font-semibold ${
                    (overview?.account.realized_pnl || 0) >= 0 ? 'text-emerald-400' : 'text-rose-400'
                  }`}
                >
                  {overview ? fmtCurrencySigned(overview.account.realized_pnl) : formatMoney(0, currency)}
                </span>
              </div>

              <div className="flex items-center gap-1.5">
                <span className="text-slate-500">{t('المستخدم', 'Pool used')}</span>
                <span className="font-mono font-semibold text-white">{tradesPct}%</span>
                <span className="h-1.5 w-10 overflow-hidden rounded bg-[#232b3a]">
                  <span
                    className="block h-full transition-all"
                    style={{ width: `${Math.min(100, tradesPct)}%`, backgroundColor: accentColor }}
                  />
                </span>
              </div>

              <div className="hidden items-center gap-1.5 md:flex">
                <span className="text-slate-500">{t('السوق', 'Outlook')}</span>
                <span
                  className={`font-mono font-medium ${
                    overview?.market_regime.tone === 'bull'
                      ? 'text-emerald-300'
                      : overview?.market_regime.tone === 'bear'
                      ? 'text-rose-300'
                      : 'text-slate-300'
                  }`}
                >
                  {overview?.market_regime.label || 'Analyzing...'}
                </span>
              </div>
            </div>
          </div>
        </div>
      </header>

      {toast && (
        <div className="mx-auto mt-3 max-w-[1440px] px-4">
          <div
            className={`flex items-center justify-between gap-3 rounded-lg border px-4 py-2.5 text-xs font-medium ${
              toast.tone === 'ok'
                ? 'border-emerald-500/35 bg-emerald-500/10 text-emerald-200'
                : toast.tone === 'warn'
                ? 'border-amber-500/35 bg-amber-500/10 text-amber-200'
                : 'border-rose-500/35 bg-rose-500/10 text-rose-200'
            }`}
          >
            <span>{toast.text}</span>
            <button onClick={() => setToast(null)} className="opacity-70 hover:opacity-100">
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      )}

      <main
        className={`mx-auto px-4 py-5 pb-24 ${
          tab === 'command' ? 'max-w-[1440px]' : 'max-w-6xl'
        }`}
      >
        {tab === 'command' && (
          <CommandCenter
            lang={lang}
            theme={theme}
            currency={currency}
            brokerId={activeBroker}
            data={overview}
            timeframe={timeframe}
            onTimeframeChange={setTimeframe}
            activityWindow={activityWindow}
            onActivityWindowChange={setActivityWindow}
            onRefreshOverview={refreshOverview}
          />
        )}
        {tab === 'brokers' && (
          <BrokerCards
            brokers={brokers}
            configExport={configExport}
            onRefresh={refreshBrokers}
            lang={lang}
            theme={theme}
          />
        )}
        {tab === 'terminal' && (
          <TradingTerminal
            brokerId={activeBroker}
            onBrokerChange={setActiveBroker}
            strategies={strategies}
            lang={lang}
            theme={theme}
            currency={currency}
          />
        )}
        {tab === 'backtest' && (
          <BacktestPanel strategies={strategies} lang={lang} theme={theme} currency={currency} />
        )}
        {tab === 'costs' && <CostCalculator lang={lang} theme={theme} currency={currency} />}
      </main>

      <SettingsModal
        open={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        onSaved={refreshOverview}
        lang={lang}
        theme={theme}
      />

      {/* Global Emergency STOP Confirmation Modal */}
      {confirmStopOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
          <div className="w-full max-w-sm rounded-xl border border-rose-500/40 bg-[#121621] p-5 shadow-2xl">
            <div className="flex items-center gap-2 text-rose-300">
              <OctagonAlert className="h-5 w-5" />
              <h3 className="text-sm font-bold text-white">
                {t('إيقاف جميع الاستراتيجيات الآلية؟', 'Stop all automated strategies?')}
              </h3>
            </div>
            <p className="mt-2 text-xs leading-relaxed text-slate-300">
              {t(
                'سيتم إيقاف البوت الآلي عن فتح أو فحص أي صفقات جديدة. المراكز المفتوحة حالياً ستبقى مفتوحة حتى تغلقها يدوياً.',
                'This immediately pauses all automated bot loops. Existing open positions remain open until you close them.'
              )}
            </p>
            <div className="mt-4 flex justify-end gap-2">
              <button
                onClick={() => setConfirmStopOpen(false)}
                className="rounded-lg border border-[#2a344d] px-3.5 py-1.5 text-xs text-slate-300 hover:text-white"
              >
                {t('إلغاء', 'Cancel')}
              </button>
              <button
                onClick={() => void executeEmergencyStop()}
                disabled={masterBusy}
                className="rounded-lg bg-rose-600 px-4 py-1.5 text-xs font-bold text-white hover:bg-rose-500 disabled:opacity-60"
              >
                {masterBusy ? '...' : t('تأكيد الإيقاف', 'Stop all')}
              </button>
            </div>
          </div>
        </div>
      )}

      <TutorialOverlay
        open={showTutorial}
        onClose={() => setShowTutorial(false)}
        onSelectTab={setTab}
        lang={lang}
      />
    </div>
  )
}
