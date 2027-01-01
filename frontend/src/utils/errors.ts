/**
 * Converts technical backend/network errors into clear, actionable messages
 * in the active UI language (Arabic or English).
 */
export function formatUserError(err: unknown, lang: 'ar' | 'en'): string {
  const raw = err instanceof Error ? err.message : String(err ?? '')
  // Strip accidental Python KeyError single quotes or surrounding whitespace
  const msg = raw.trim().replace(/^['"]+|['"]+$/g, '')
  const lower = msg.toLowerCase()

  const t = (ar: string, en: string) => (lang === 'ar' ? ar : en)

  if (!msg) {
    return t(
      'حدث خطأ غير متوقع، يرجى المحاولة مرة أخرى.',
      'An unexpected error occurred. Please try again.'
    )
  }

  // Network / backend unreachable
  if (
    lower.includes('failed to fetch') ||
    lower.includes('networkerror') ||
    lower.includes('load failed') ||
    lower.includes('econnrefused') ||
    lower.includes('http 502') ||
    lower.includes('http 503')
  ) {
    return t(
      'تعذر الاتصال بالخادم حالياً — تأكد من أن خادم الـ Backend يعمل ثم أعد المحاولة.',
      'Cannot reach the backend server right now — make sure the backend is running and try again.'
    )
  }

  // Position not found (already closed or paper session restarted)
  if (lower.includes('position') && lower.includes('not found')) {
    return t(
      'هذه الصفقة لم تعد مفتوحة (قد تكون أُغلقت مسبقاً أو أُعيد تشغيل جلسة التداول التجريبي). تم تحديث القائمة تلقائياً.',
      'This position is no longer open (it may have already been closed or the paper session restarted). The list has been refreshed.'
    )
  }

  // Spot holding not found
  if (lower.includes('spot holding') && lower.includes('not found')) {
    return t(
      'هذا المركز غير موجود حالياً في حساب Spot. تم تحديث البيانات.',
      'This Spot holding is no longer available in the account. Data has been refreshed.'
    )
  }

  // Insufficient balance
  if (lower.includes('insufficient') && lower.includes('balance')) {
    const nums = msg.match(/\$[\d,.]+/g)
    if (nums && nums.length >= 2) {
      return t(
        `الرصيد المتاح غير كافٍ لتنفيذ هذه الصفقة (المطلوب ${nums[0]} والمتاح ${nums[1]}). قلّل الكمية أو أغلق بعض المراكز المفتوحة أولاً.`,
        `Insufficient available balance for this order (need ${nums[0]}, available ${nums[1]}). Reduce quantity or close some open positions first.`
      )
    }
    return t(
      'الرصيد المتاح غير كافٍ لتنفيذ هذه الصفقة. قلّل الكمية أو أغلق بعض المراكز المفتوحة أولاً.',
      'Insufficient available balance for this order. Reduce quantity or close open positions first.'
    )
  }

  // Short selling disabled (Binance Spot)
  if (lower.includes('short selling is disabled') || lower.includes('spot mode')) {
    return t(
      'البيع على المكشوف (Short) غير متاح في وضع Spot — يمكنك استخدام Paper Trading أو Exness أو Capital.com لصفقات البيع.',
      'Short selling is disabled in Spot mode — use Paper Trading, Exness, or Capital.com to open short positions.'
    )
  }

  // Missing API keys / credentials
  if (
    lower.includes('requires binance_api_key') ||
    lower.includes('requires api_key') ||
    lower.includes('not authenticated') ||
    lower.includes('unable to authenticate')
  ) {
    return t(
      'يتطلب هذا الوضع إدخال مفاتيح API أولاً من زر «مفاتيح API» في تبويب إدارة المنصات، أو التبديل إلى وضع PAPER للتجربة بدون مفاتيح.',
      'This mode requires API keys first (click API Keys in Broker Management), or switch to PAPER mode to test without keys.'
    )
  }

  // Invalid quantity / validation errors
  if (lower.includes('quantity') && (lower.includes('greater than') || lower.includes('valid number'))) {
    return t(
      'الكمية غير صالحة — يرجى إدخال رقم أكبر من صفر.',
      'Invalid quantity — please enter a number greater than zero.'
    )
  }

  // Insufficient candles
  if (lower.includes('insufficient candles')) {
    return t(
      'عدد الشموع التاريخية غير كافٍ لتشغيل الاختبار — جرّب زيادة عدد الشموع إلى 100 على الأقل.',
      'Not enough historical candles to run the backtest — try increasing the bar count to at least 100.'
    )
  }

  // API Auth Token required (VPS security)
  if (lower.includes('api authentication token required') || lower.includes('http 401')) {
    return t(
      'هذا السيرفر محمي برمز أمان (API_AUTH_TOKEN) — افتح «الإعدادات ← AI والأمان» وأدخل الرمز للمتابعة.',
      'This server requires an API Auth Token — open Settings → AI & Security and enter your token.'
    )
  }

  // Binance filter / API key errors
  if (lower.includes('binance error (-2015)') || lower.includes('invalid api-key')) {
    return t(
      'مفتاح Binance API غير صالح أو لا يمتلك صلاحية التداول (تأكد أنك تستخدم مفاتيح testnet.binance.vision لوضع Testnet).',
      'Invalid Binance API key or missing trading permission (make sure you use testnet.binance.vision keys for Testnet).'
    )
  }
  if (lower.includes('binance error (-1013)') || lower.includes('lot_size') || lower.includes('notional')) {
    return t(
      'الكمية أو قيمة الصفقة تخالف فلاتر Binance (الحد الأدنى minQty أو minNotional) — جرّب زيادة الكمية قليلاً.',
      'Order quantity or value violates Binance LOT_SIZE / NOTIONAL filters — try increasing the quantity.'
    )
  }
  if (lower.includes('binance error (-2010)') || lower.includes('account has insufficient balance')) {
    return t(
      'رصيد حساب Binance غير كافٍ لتنفيذ هذا الأمر — قلّل الكمية أو تحقق من الرصيد المتاح في الحساب.',
      'Insufficient Binance account balance for this order — reduce quantity or check available balance.'
    )
  }

  // AI provider errors (Gemini / OpenAI)
  if (lower.includes('no longer available') && lower.includes('gemini')) {
    return t(
      'نموذج Gemini المحدد لم يعد متاحاً — اختر gemini-3.5-flash-lite من قائمة النماذج ثم احفظ.',
      'The selected Gemini model is no longer available — pick gemini-3.5-flash-lite and save.'
    )
  }
  if (lower.includes('timed out') && lower.includes('model')) {
    return t(
      'استغرق نموذج الذكاء الاصطناعي وقتاً طويلاً للرد — جرّب نموذجاً أسرع مثل gemini-3.5-flash-lite.',
      'The AI model timed out — try a faster model such as gemini-3.5-flash-lite.'
    )
  }
  if (lower.includes('gemini api error (400)') || lower.includes('api key not valid')) {
    return t(
      'مفتاح Gemini API غير صالح — تأكد من نسخه بشكل صحيح من Google AI Studio.',
      'Invalid Gemini API key — double-check your key from Google AI Studio.'
    )
  }

  // Raw HTTP 404 fallback (wrong backend on port / backend outdated or stopped)
  if (lower === 'http 404' || lower === 'not found') {
    return t(
      'مسار الـ API غير موجود على الخادم (تأكد أن خادم البوت يعمل على المنفذ 8010 وأعد التشغيل عبر restart.ps1).',
      'API endpoint not found on the server (make sure the trading bot backend is running on port 8010 and run restart.ps1).'
    )
  }

  // Raw HTTP 500 fallback
  if (lower === 'http 500' || lower.includes('internal server error')) {
    return t(
      'واجه الخادم خطأً مؤقتاً أثناء معالجة الطلب — أعد المحاولة بعد لحظات.',
      'The server encountered a temporary error while processing your request — please try again.'
    )
  }

  return msg
}
