import React, { useEffect, useRef, useState } from 'react'
import {
  Activity,
  ArrowLeft,
  ArrowRight,
  BarChart3,
  BookOpen,
  Calculator,
  CheckCircle2,
  GripHorizontal,
  KeyRound,
  Layers,
  RotateCcw,
  Sparkles,
  X,
} from 'lucide-react'

import { usePersistedState } from '../utils/usePersistedState'

export type AppTab = 'command' | 'brokers' | 'terminal' | 'backtest' | 'costs'

interface Props {
  open: boolean
  onClose: () => void
  onSelectTab: (tab: AppTab) => void
  lang: 'ar' | 'en'
}

interface Step {
  tab: AppTab
  icon: React.ReactNode
  badgeAr: string
  badgeEn: string
  titleAr: string
  titleEn: string
  descAr: string
  descEn: string
  bulletsAr: string[]
  bulletsEn: string[]
  tipAr: string
  tipEn: string
}

const STEPS: Step[] = [
  {
    tab: 'brokers',
    icon: <Layers className="h-5 w-5 text-emerald-400" />,
    badgeAr: 'الخطوة 1 من 5 · إدارة المنصات',
    badgeEn: 'Step 1 of 5 · Broker Management',
    titleAr: 'اختيار المنصة ووضع التشغيل الآمن',
    titleEn: 'Choose Your Broker & Safe Mode',
    descAr:
      'كل منصة هنا تعمل بنفس الواجهة الموحدة (BaseBroker). محرك Paper Trading متصل تلقائياً برصيد افتراضي $10,000 لتجربة كل شيء بدون مخاطرة.',
    descEn:
      'Every broker implements the same unified BaseBroker interface. Paper Trading is connected by default with $10,000 virtual funds so you can test everything risk-free.',
    bulletsAr: [
      'بدّل بين PAPER / TESTNET / DEMO / LIVE من الأزرار داخل كل بطاقة.',
      'اضغط "اتصال" لتفعيل أي وسيط، أو "مفاتيح API" لإدخال مفاتيح Binance Testnet أو Exness أو Capital.com.',
      'زر "نسخ الإعدادات" ينسخ حالة المنصات كملف JSON بدون كشف المفاتيح السرية.',
    ],
    bulletsEn: [
      'Switch between PAPER / TESTNET / DEMO / LIVE right inside each broker card.',
      'Click Connect to activate a broker, or API Keys to configure Binance Testnet, Exness, or Capital.com.',
      'Copy configuration exports a sanitized JSON snapshot without exposing secrets.',
    ],
    tipAr: 'نصيحة: ابدأ بـ Paper Trading أولاً، ثم انتقل إلى Binance Testnet.',
    tipEn: 'Tip: Start with Paper Trading first, then move to Binance Testnet.',
  },
  {
    tab: 'terminal',
    icon: <Activity className="h-5 w-5 text-emerald-400" />,
    badgeAr: 'الخطوة 2 من 5 · منصة التداول',
    badgeEn: 'Step 2 of 5 · Trading Terminal',
    titleAr: 'قراءة السوق وتنفيذ أول صفقة تجريبية',
    titleEn: 'Inspect Market & Place Your First Paper Order',
    descAr:
      'في تبويب "التداول والـ Bot" يمكنك متابعة حركة السعر وتنفيذ صفقات شراء أو بيع فورية ومراقبة الأرباح والخسائر لحظياً.',
    descEn:
      'In Terminal & Bot, inspect live/simulated price charts, execute instant Market orders, and track real-time unrealized PnL.',
    bulletsAr: [
      'اختر الوسيط (Paper Trading Engine)، الزوج (مثلاً BTCUSDT أو XAUUSD)، والإطار الزمني (1h).',
      'أدخل الكمية (مثلاً 0.05) وأضف Stop Loss و Take Profit اختيارياً ثم اضغط "شراء BUY" أو "بيع SELL".',
      'تظهر صفقتك فوراً في جدول "المراكز المفتوحة" ويمكنك إغلاقها بضغطة زر "إغلاق".',
    ],
    bulletsEn: [
      'Pick a broker (Paper Trading Engine), symbol (BTCUSDT or XAUUSD), and timeframe (1h).',
      'Enter quantity (e.g. 0.05), optional Stop Loss & Take Profit, then click BUY or SELL.',
      'Your trade appears immediately under Open Positions and can be closed with one click.',
    ],
    tipAr: 'ملاحظة: في وضع Binance Spot لا يُسمح بالبيع المكشوف (Short)، بينما Paper وExness وCapital تدعمه.',
    tipEn: 'Note: Binance Spot disables native shorting, whereas Paper, Exness, and Capital support it.',
  },
  {
    tab: 'terminal',
    icon: <Sparkles className="h-5 w-5 text-amber-400" />,
    badgeAr: 'الخطوة 3 من 5 · البوت الآلي',
    badgeEn: 'Step 3 of 5 · Strategy Bot Runner',
    titleAr: 'تشغيل التداول الآلي بالاستراتيجيات',
    titleEn: 'Run Automated Strategies Safely',
    descAr:
      'قسم "تشغيل البوت الآلي" يفحص الشموع تلقائياً، يحسب حجم الصفقة عبر RiskManager، وينفذ الإشارات على الوسيط المختار.',
    descEn:
      'The Automated Strategy Runner evaluates incoming candles, calculates risk-adjusted size via RiskManager, and executes signals.',
    bulletsAr: [
      'اختر الاستراتيجية: EMA Crossover + ATR Risk (تتبع اتجاه) أو RSI Mean Reversion (ارتداد سعري).',
      'جرّب زر "فحص إشارة (Step)" أولاً لتنفيذ فحص واحد ورؤية قرار البوت في السجل بالأسفل.',
      'عند الجاهزية اضغط "تشغيل (Start)" للمتابعة التلقائية المستمرة، و"إيقاف" في أي لحظة.',
    ],
    bulletsEn: [
      'Choose a strategy: EMA Crossover + ATR Risk (trend-following) or RSI Mean Reversion.',
      'Click Step first to run a single evaluation and inspect the signal log below.',
      'Press Start for continuous automated polling, and Stop anytime.',
    ],
    tipAr: 'كل أمر ينفذه البوت يُحفظ تلقائياً في قاعدة بيانات SQLite المحلية.',
    tipEn: 'Every order executed by the bot is automatically persisted in local SQLite storage.',
  },
  {
    tab: 'backtest',
    icon: <BarChart3 className="h-5 w-5 text-sky-400" />,
    badgeAr: 'الخطوة 4 من 5 · الاختبار التاريخي',
    badgeEn: 'Step 4 of 5 · Multi-Broker Backtesting',
    titleAr: 'اختبار الاستراتيجية ومقارنة المنصات الثلاث',
    titleEn: 'Backtest & Compare All 3 Brokers Net of Costs',
    descAr:
      'قبل المخاطرة بأي رصيد، اختبر نفس الاستراتيجية على بيانات تاريخية وقارن صافي النتيجة بعد العمولات والسبريد.',
    descEn:
      'Before risking real capital, run your strategy on historical candles and compare net results across all three brokers.',
    bulletsAr: [
      'حدد الاستراتيجية، الزوج، عدد الشموع (مثلاً 250)، رأس المال، ونسبة المخاطرة لكل صفقة (1.5%).',
      'اضغط "تشغيل الاختبار" لعرض منحنى نمو رأس المال، نسبة النجاح، وأقصى تراجع (Max Drawdown).',
      'انظر للجدول بالأسفل لمقارنة Binance Spot مقابل Exness مقابل Capital.com على نفس الشموع.',
    ],
    bulletsEn: [
      'Pick strategy, symbol, bar count (e.g. 250), capital, and risk % per trade (1.5%).',
      'Click Run Backtest to view the equity curve, win rate, and max drawdown.',
      'Inspect the bottom table comparing Binance Spot, Exness, and Capital.com on identical bars.',
    ],
    tipAr: 'تستطيع جلب شموع Binance الحقيقية للاختبار بدون إدخال أي مفتاح API.',
    tipEn: 'Historical Binance candles work out of the box with zero API keys.',
  },
  {
    tab: 'costs',
    icon: <Calculator className="h-5 w-5 text-emerald-400" />,
    badgeAr: 'الخطوة 5 من 5 · التكاليف والانتقال لـ Testnet',
    badgeEn: 'Step 5 of 5 · Costs & Going to Testnet',
    titleAr: 'حساب العمولات والربط مع Binance Testnet',
    titleEn: 'Estimate Fees & Connect Binance Testnet',
    descAr:
      'استخدم حاسبة التكاليف لتعرف أثر التداول المتكرر على أرباحك، وعندما تكون جاهزاً اربط مفاتيح Binance Testnet المجانية.',
    descEn:
      'Use the Cost Calculator to measure high-frequency fee drag, then connect free Binance Spot Testnet keys when ready.',
    bulletsAr: [
      'حرّك شرائح قيمة الصفقة والعمولة والسبريد وعدد الصفقات اليومية لمقارنة التكلفة الشهرية بين المنصات.',
      'لربط Binance Testnet: أنشئ مفتاحاً مجانياً من testnet.binance.vision ثم أدخله في بطاقة Binance -> مفاتيح API.',
      'للربط الدائم عند إعادة التشغيل، ضع المفاتيح في ملف .env داخل مجلد المشروع.',
    ],
    bulletsEn: [
      'Adjust trade size, fee %, spread bps, and trades/day to compare 30-day costs across brokers.',
      'To connect Binance Testnet: generate free keys at testnet.binance.vision and paste them in Binance -> API Keys.',
      'For persistent credentials across restarts, store them in the project .env file.',
    ],
    tipAr: 'يمكنك إعادة فتح هذا الدليل في أي وقت من زر "دليل الاستخدام" في الشريط العلوي.',
    tipEn: 'You can reopen this guide anytime from the Tutorial button in the top header.',
  },
]

const TUTORIAL_STEP_KEY = 'mbtb_tutorial_step'

function loadSavedStep(): number {
  const raw = localStorage.getItem(TUTORIAL_STEP_KEY)
  const parsed = raw !== null ? Number(raw) : 0
  if (Number.isInteger(parsed) && parsed >= 0 && parsed < STEPS.length) {
    return parsed
  }
  return 0
}

export const TutorialOverlay: React.FC<Props> = ({
  open,
  onClose,
  onSelectTab,
  lang,
}) => {
  const [index, setIndex] = useState<number>(() => loadSavedStep())
  const [offset, setOffset] = usePersistedState<{ x: number; y: number }>('mbtb_tutorial_offset', { x: 0, y: 0 })
  const [dragging, setDragging] = useState(false)

  const cardRef = useRef<HTMLDivElement | null>(null)
  const dragOriginRef = useRef<{
    pointerX: number
    pointerY: number
    startX: number
    startY: number
    baseLeft: number
    baseTop: number
    width: number
    height: number
  } | null>(null)

  const t = (ar: string, en: string) => (lang === 'ar' ? ar : en)
  const step = STEPS[index]

  useEffect(() => {
    localStorage.setItem(TUTORIAL_STEP_KEY, String(index))
  }, [index])

  const goToStep = (nextIndex: number) => {
    const clamped = Math.max(0, Math.min(STEPS.length - 1, nextIndex))
    setIndex(clamped)
    onSelectTab(STEPS[clamped].tab)
  }

  useEffect(() => {
    if (!dragging) return

    const handleMove = (e: PointerEvent) => {
      const origin = dragOriginRef.current
      if (!origin) return

      const dx = e.clientX - origin.pointerX
      const dy = e.clientY - origin.pointerY
      let nextX = origin.startX + dx
      let nextY = origin.startY + dy

      // Keep at least part of the card comfortably inside the viewport
      const margin = 16
      const minX = margin - origin.baseLeft
      const maxX = window.innerWidth - margin - (origin.baseLeft + origin.width)
      const minY = margin - origin.baseTop
      const maxY = window.innerHeight - margin - (origin.baseTop + origin.height)

      if (minX <= maxX) nextX = Math.max(minX, Math.min(maxX, nextX))
      if (minY <= maxY) nextY = Math.max(minY, Math.min(maxY, nextY))

      setOffset({ x: Math.round(nextX), y: Math.round(nextY) })
    }

    const handleUp = () => {
      setDragging(false)
      dragOriginRef.current = null
    }

    window.addEventListener('pointermove', handleMove)
    window.addEventListener('pointerup', handleUp)
    return () => {
      window.removeEventListener('pointermove', handleMove)
      window.removeEventListener('pointerup', handleUp)
    }
  }, [dragging])

  if (!open) return null

  const isFirst = index === 0
  const isLast = index === STEPS.length - 1
  const hasMoved = offset.x !== 0 || offset.y !== 0

  const startDrag = (e: React.PointerEvent<HTMLDivElement>) => {
    // Ignore clicks on buttons inside the drag header
    if ((e.target as HTMLElement).closest('button')) return
    const rect = cardRef.current?.getBoundingClientRect()
    if (!rect) return

    e.preventDefault()
    dragOriginRef.current = {
      pointerX: e.clientX,
      pointerY: e.clientY,
      startX: offset.x,
      startY: offset.y,
      baseLeft: rect.left - offset.x,
      baseTop: rect.top - offset.y,
      width: rect.width,
      height: rect.height,
    }
    setDragging(true)
  }

  const finish = () => {
    localStorage.setItem('mbtb_tutorial_seen', '1')
    onClose()
  }

  return (
    <div className="pointer-events-none fixed inset-x-0 bottom-4 z-50 mx-auto max-w-2xl px-4">
      <div
        ref={cardRef}
        style={{ transform: `translate3d(${offset.x}px, ${offset.y}px, 0)` }}
        className={`pointer-events-auto rounded-2xl border bg-[#111622]/95 shadow-2xl shadow-black/70 backdrop-blur-md ${
          dragging ? 'border-emerald-400/70 ring-2 ring-emerald-500/25' : 'border-emerald-500/35'
        }`}
      >
        {/* Draggable Top Handle Bar */}
        <div
          onPointerDown={startDrag}
          className={`flex items-center justify-between rounded-t-2xl border-b border-[#1e2538] bg-[#151c2c]/90 px-4 py-2 select-none touch-none ${
            dragging ? 'cursor-grabbing' : 'cursor-grab'
          }`}
          title={t('اسحب لتحريك النافذة', 'Drag to move window')}
        >
          <div className="flex items-center gap-2 text-[11px] text-slate-400">
            <GripHorizontal className="h-4 w-4 text-emerald-400" />
            <span>{t('اسحب من هنا لتحريك النافذة', 'Drag here to move window')}</span>
          </div>

          <div className="flex items-center gap-1">
            {hasMoved && (
              <button
                onClick={() => setOffset({ x: 0, y: 0 })}
                className="rounded-md p-1 text-slate-400 transition hover:bg-[#1b2234] hover:text-emerald-300"
                title={t('إعادة للموضع الافتراضي', 'Reset position')}
              >
                <RotateCcw className="h-3.5 w-3.5" />
              </button>
            )}
            <button
              onClick={finish}
              className="rounded-md p-1 text-slate-400 transition hover:bg-[#1b2234] hover:text-white"
              title={t('إغلاق الدليل', 'Close tutorial')}
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        {/* Body */}
        <div className="p-5">
          {/* Header Row */}
          <div
            onPointerDown={startDrag}
            className={`flex items-center gap-2.5 select-none touch-none ${
              dragging ? 'cursor-grabbing' : 'cursor-grab'
            }`}
          >
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-emerald-500/15 ring-1 ring-emerald-500/30">
              {step.icon}
            </div>
            <div>
              <span className="text-[11px] font-semibold text-emerald-400">
                {t(step.badgeAr, step.badgeEn)}
              </span>
              <h3 className="text-sm font-bold text-white sm:text-base">
                {t(step.titleAr, step.titleEn)}
              </h3>
            </div>
          </div>

          {/* Description */}
          <p className="mt-3 text-xs leading-relaxed text-slate-300 sm:text-sm">
            {t(step.descAr, step.descEn)}
          </p>

          {/* Bullets */}
          <ul className="mt-3 space-y-1.5 rounded-xl border border-[#232b3e] bg-[#0b0e14]/90 p-3.5 text-xs text-slate-200">
            {(lang === 'ar' ? step.bulletsAr : step.bulletsEn).map((item, i) => (
              <li key={i} className="flex items-start gap-2">
                <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-400" />
                <span className="leading-relaxed">{item}</span>
              </li>
            ))}
          </ul>

          {/* Tip */}
          <div className="mt-3 flex items-center gap-2 rounded-lg border border-amber-500/20 bg-amber-500/10 px-3 py-2 text-[11px] text-amber-200">
            <KeyRound className="h-3.5 w-3.5 shrink-0 text-amber-400" />
            <span>{t(step.tipAr, step.tipEn)}</span>
          </div>

          {/* Footer Controls */}
          <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-[#1e2538] pt-3.5">
            {/* Progress Dots */}
            <div className="flex items-center gap-1.5">
              {STEPS.map((s, i) => (
                <button
                  key={i}
                  onClick={() => goToStep(i)}
                  className={`h-2 rounded-full transition-all ${
                    i === index ? 'w-6 bg-emerald-400' : 'w-2 bg-slate-600 hover:bg-slate-400'
                  }`}
                  aria-label={`Step ${i + 1}`}
                />
              ))}
            </div>

            <div className="flex items-center gap-2">
              <button
                onClick={finish}
                className="rounded-lg px-3 py-1.5 text-xs text-slate-400 hover:text-white"
              >
                {t('تخطي', 'Skip')}
              </button>

              {!isFirst && (
                <button
                  onClick={() => goToStep(index - 1)}
                  className="inline-flex items-center gap-1 rounded-lg border border-[#2a344d] bg-[#171d2c] px-3 py-1.5 text-xs font-medium text-slate-200 hover:border-slate-500"
                >
                  {lang === 'ar' ? <ArrowRight className="h-3.5 w-3.5" /> : <ArrowLeft className="h-3.5 w-3.5" />}
                  {t('السابق', 'Prev')}
                </button>
              )}

              {isLast ? (
                <button
                  onClick={finish}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-500 px-4 py-1.5 text-xs font-bold text-slate-950 hover:bg-emerald-400"
                >
                  <BookOpen className="h-3.5 w-3.5" />
                  {t('ابدأ التداول الآن', 'Start Trading')}
                </button>
              ) : (
                <button
                  onClick={() => goToStep(index + 1)}
                  className="inline-flex items-center gap-1 rounded-lg bg-emerald-500 px-4 py-1.5 text-xs font-bold text-slate-950 hover:bg-emerald-400"
                >
                  {t('التالي', 'Next')}
                  {lang === 'ar' ? <ArrowLeft className="h-3.5 w-3.5" /> : <ArrowRight className="h-3.5 w-3.5" />}
                </button>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
