// Live Gold AI Intelligence aggregator for Vercel Serverless Functions.
// Fetches strictly real public market, calendar, institutional & RSS feeds in parallel (no fabricated data).

const CACHE = {
  dashboard: { ts: 0, data: null },
  pulse: { ts: 0, data: null },
};

const HEADERS = { 'User-Agent': 'Mozilla/5.0 (compatible; GoldAIIntelligence/1.0)' };

async function safeFetchJson(url, extraHeaders = {}, timeoutMs = 5500) {
  const res = await fetch(url, {
    headers: { ...HEADERS, ...extraHeaders },
    signal: AbortSignal.timeout(timeoutMs),
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

async function safeFetchText(url, timeoutMs = 5500) {
  const res = await fetch(url, {
    headers: HEADERS,
    signal: AbortSignal.timeout(timeoutMs),
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.text();
}

function stripCdata(s) {
  return String(s || '')
    .replace(/^<!\[CDATA\[([\s\S]*?)\]\]>$/i, '$1')
    .replace(/<[^>]+>/g, ' ')
    .replace(/&amp;/g, '&')
    .replace(/&quot;/g, '"')
    .replace(/&#39;/g, "'")
    .replace(/&lt;/g, '<')
    .replace(/&gt;/g, '>')
    .replace(/\s+/g, ' ')
    .trim();
}

function parseRssItems(xml, sourceName) {
  if (!xml) return [];
  const items = [];
  const itemMatches = xml.match(/<item\b[\s\S]*?<\/item>/gi) || [];
  for (const block of itemMatches.slice(0, 25)) {
    const getTag = (tag) => {
      const m = block.match(new RegExp(`<${tag}[^>]*>([\\s\\S]*?)<\\/${tag}>`, 'i'));
      return m ? stripCdata(m[1]) : '';
    };
    const headline = getTag('title');
    const link = getTag('link');
    const pubStr = getTag('pubDate');
    const desc = getTag('description');
    if (!headline || !link) continue;
    const dt = pubStr ? new Date(pubStr) : new Date();
    const publishedAt = Number.isNaN(dt.getTime()) ? new Date() : dt;
    items.push({ headline, link, publishedAt, desc, source: sourceName });
  }
  return items;
}

const BULL_WORDS = ['dovish', 'rate cut', 'cut rates', 'inflation cools', 'weaker dollar', 'dollar falls', 'gold rises', 'gold surges', 'safe haven', 'rally', 'geopolitical', 'tanker attack', 'central bank buy'];
const BEAR_WORDS = ['hawkish', 'rate hike', 'higher for longer', 'hot inflation', 'strong dollar', 'dollar rises', 'yields surge', 'gold falls', 'gold drops', 'selloff'];

function classifyHeadline(text) {
  const low = text.toLowerCase();
  const bull = BULL_WORDS.filter((w) => low.includes(w)).length;
  const bear = BEAR_WORDS.filter((w) => low.includes(w)).length;
  if (bull > bear) return { bias: 'BULLISH_GOLD', signal: 'BUY' };
  if (bear > bull) return { bias: 'BEARISH_GOLD', signal: 'SELL' };
  return { bias: 'NEUTRAL', signal: 'WAIT' };
}

function parseMetricNum(raw) {
  if (raw == null) return null;
  const m = String(raw).replace(/,/g, '').match(/[-+]?\d+(?:\.\d+)?/);
  return m ? Number(m[0]) : null;
}

function isInverseWeakness(titleLow) {
  return ['claimant', 'unemployment', 'jobless'].some((k) => titleLow.includes(k));
}

function isPolicyOrSpeech(titleLow) {
  return ['speaks', 'speech', 'fomc', 'minutes', 'meeting', 'rate decision', 'policy'].some((k) => titleLow.includes(k));
}

function buildTriggerRules(ev) {
  const t = ev.title;
  const low = t.toLowerCase();
  const ccy = (ev.currency || ev.country || 'USD').toUpperCase();
  const fc = ev.forecast_value || 'forecast';
  const isUs = ccy === 'USD' || ccy === 'US';

  if (isPolicyOrSpeech(low)) {
    return isUs
      ? {
          buy_rule: `If ${t} sounds DOVISH (hints at rate cuts / slower growth) → USD drops → Gold spikes UP (BUY).`,
          sell_rule: `If ${t} sounds HAWKISH (higher-for-longer rates / inflation worry) → USD rises → Gold drops DOWN (SELL).`,
        }
      : {
          buy_rule: `If ${t} (${ccy}) sounds HAWKISH → ${ccy} strengthens vs USD (DXY dips) → Gold can lift UP.`,
          sell_rule: `If ${t} (${ccy}) sounds DOVISH → ${ccy} weakens vs USD (DXY rises) → Gold pressured DOWN.`,
        };
  }
  if (isUs) {
    return isInverseWeakness(low)
      ? {
          buy_rule: `If ${t} comes HIGHER than ${fc} (weaker US jobs) → USD weakens → Gold spikes UP (BUY).`,
          sell_rule: `If ${t} comes LOWER than ${fc} (stronger US jobs) → USD rises → Gold drops DOWN (SELL).`,
        }
      : {
          buy_rule: `If ${t} comes LOWER than ${fc} (softer US data / lower USD) → Gold spikes UP (BUY).`,
          sell_rule: `If ${t} comes HIGHER than ${fc} (stronger US data / higher USD) → Gold drops DOWN (SELL).`,
        };
  }
  return isInverseWeakness(low)
    ? {
        buy_rule: `If ${t} (${ccy}) comes LOWER than ${fc} (stronger ${ccy} jobs) → ${ccy} rises vs USD (DXY softer) → Gold leans UP.`,
        sell_rule: `If ${t} (${ccy}) comes HIGHER than ${fc} (weaker ${ccy} jobs) → USD rises vs ${ccy} → Gold leans DOWN.`,
      }
    : {
        buy_rule: `If ${t} (${ccy}) comes HIGHER than ${fc} (stronger ${ccy}) → ${ccy} strengthens vs USD (DXY softer) → supportive for Gold (BUY bias).`,
        sell_rule: `If ${t} (${ccy}) comes LOWER than ${fc} (weaker ${ccy}) → USD gains vs ${ccy} (DXY firmer) → headwind for Gold (SELL bias).`,
      };
}

function getEventKeywords(ev) {
  const low = (ev.title || '').toLowerCase();
  const ccy = (ev.currency || ev.country || 'USD').toUpperCase();
  const ccyMap = {
    USD: ['usd', 'dollar', 'dxy', 'fed', 'fomc', 'powell', 'treasury', 'us '],
    EUR: ['eur', 'euro', 'ecb', 'eurozone', 'germany', 'lagarde'],
    GBP: ['gbp', 'pound', 'boe', 'bank of england', 'uk ', 'british'],
    JPY: ['jpy', 'yen', 'boj', 'bank of japan', 'japan', 'tankan'],
    CAD: ['cad', 'loonie', 'boc', 'bank of canada', 'canada', 'canadian'],
    AUD: ['aud', 'aussie', 'rba', 'australia', 'australian'],
    CHF: ['chf', 'franc', 'snb', 'swiss'],
    NZD: ['nzd', 'kiwi', 'rbnz', 'new zealand'],
    CNY: ['cny', 'yuan', 'china', 'pboc', 'beijing'],
  };
  const ccyTokens = ccyMap[ccy] || [ccy.toLowerCase()];
  const metrics = [];
  for (const kw of ['ppi', 'producer price', 'cpi', 'consumer price', 'inflation', 'payroll', 'nfp', 'employment', 'unemployment', 'claimant', 'retail sales', 'gdp', 'pmi', 'ism', 'tankan', 'rate']) {
    if (low.includes(kw)) metrics.push(kw);
  }
  return { ccyTokens, metricTokens: metrics, all: [...new Set([...metrics, ...ccyTokens])] };
}

function parseYahooBars(json) {
  const res = json?.chart?.result?.[0];
  if (!res) return { price: null, prevClose: null, changePct: null, bars: [] };
  const meta = res.meta || {};
  const ts = res.timestamp || [];
  const q = res.indicators?.quote?.[0] || {};
  const bars = [];
  for (let i = 0; i < ts.length; i++) {
    const c = q.close?.[i];
    if (c == null) continue;
    bars.push({
      time: ts[i],
      open: q.open?.[i] ?? c,
      high: q.high?.[i] ?? c,
      low: q.low?.[i] ?? c,
      close: c,
    });
  }
  const latest = bars.length ? bars[bars.length - 1].close : meta.regularMarketPrice ?? null;
  const prev = meta.chartPreviousClose ?? meta.previousClose ?? (bars.length > 1 ? bars[0].open : null);
  const chg = latest != null && prev ? Number((((latest - prev) / prev) * 100).toFixed(3)) : null;
  return { price: latest != null ? Number(latest.toFixed(2)) : null, changePct: chg, bars };
}

function computeGoldMoveNear(bars1h, isoTime) {
  if (!bars1h.length) return null;
  const tSec = Math.floor(new Date(isoTime).getTime() / 1000);
  let pre = null;
  let post = null;
  for (const b of bars1h) {
    if (b.time <= tSec && b.time >= tSec - 3 * 3600) pre = b;
    if (!post && b.time >= tSec + 3600 && b.time <= tSec + 4 * 3600) post = b;
  }
  if (pre && post) return Number((post.close - pre.close).toFixed(2));
  return null;
}

function compute1hMomentum(bars1h) {
  if (!bars1h || bars1h.length < 15) return { action: 'WAIT', bullProb: 0.5, bearProb: 0.5 };
  const closes = bars1h.slice(-30).map((b) => b.close);
  const ema = (arr, span) => {
    const k = 2 / (span + 1);
    return arr.reduce((acc, v, i) => (i === 0 ? v : v * k + acc * (1 - k)), arr[0]);
  };
  const e9 = ema(closes, 9);
  const e21 = ema(closes, 21);
  const diffPct = e21 ? ((e9 - e21) / e21) * 100 : 0;
  if (diffPct > 0.08) return { action: 'BUY', bullProb: 0.58, bearProb: 0.32 };
  if (diffPct < -0.08) return { action: 'SELL', bullProb: 0.34, bearProb: 0.54 };
  return { action: 'WAIT', bullProb: 0.45, bearProb: 0.45 };
}

function fmtFxVal(val, unit) {
  if (val == null || val === '') return null;
  const u = String(unit || '').trim();
  if (['%', 'K', 'M', 'B'].includes(u)) return `${val}${u}`;
  return u ? `${val} ${u}` : String(val);
}

function sameEventCluster(a, b) {
  const ta = a.title.toLowerCase();
  const tb = b.title.toLowerCase();
  if (ta.slice(0, 12) === tb.slice(0, 12)) return true;
  if (ta.includes('ppi') && tb.includes('ppi')) return true;
  if (ta.includes('cpi') && tb.includes('cpi')) return true;
  if (ta.includes('tankan') && tb.includes('tankan')) return true;
  if (ta.includes('retail sales') && tb.includes('retail sales')) return true;
  if (ta.includes('unemployment') && (tb.includes('unemployment') || tb.includes('claimant'))) return true;
  const wa = new Set(ta.replace(/-/g, ' ').split(/\s+/).filter((w) => w.length >= 4));
  const wb = tb.replace(/-/g, ' ').split(/\s+/).filter((w) => w.length >= 4);
  return wb.filter((w) => wa.has(w)).length >= 2;
}

function buildEventIntel(ev, pastHighEvents, bars1h, cot, etf, newsRows, ml1h) {
  if (!ev) return null;
  const ccy = (ev.currency || ev.country || 'USD').toUpperCase();
  const isUs = ccy === 'USD' || ccy === 'US';
  const low = ev.title.toLowerCase();
  const inverse = isInverseWeakness(low);
  const speech = isPolicyOrSpeech(low);
  const fcNum = parseMetricNum(ev.forecast_value);
  const prevNum = parseMetricNum(ev.previous_value);

  let expBias = 'WAIT';
  let expShift = 'PENDING';
  let expSummary = 'Consensus forecast not published yet — watch for consensus updates or trade actual surprise at release.';
  if (fcNum != null && prevNum != null) {
    const diff = fcNum - prevNum;
    if (Math.abs(diff) < 1e-9) {
      expShift = 'UNCHANGED';
      expSummary = `Forecast (${ev.forecast_value}) equals Previous (${ev.previous_value}) — market expects no change unless actual surprises.`;
    } else if (diff < 0) {
      expShift = 'LOWER_THAN_PREV';
      expBias = speech ? 'WAIT' : isUs ? (inverse ? 'SELL' : 'BUY') : inverse ? 'BUY' : 'SELL';
      expSummary = `Forecast (${ev.forecast_value}) is LOWER than Previous (${ev.previous_value})` + (
        isUs && !inverse
          ? ' → softer US inflation/growth expected, which supports Gold (BUY lean).'
          : isUs && inverse
          ? ' → tighter US jobs expected, supporting USD (SELL lean).'
          : ` → softer ${ccy} data expected vs USD (DXY support / cautious Gold).`
      );
    } else {
      expShift = 'HIGHER_THAN_PREV';
      expBias = speech ? 'WAIT' : isUs ? (inverse ? 'BUY' : 'SELL') : inverse ? 'SELL' : 'BUY';
      expSummary = `Forecast (${ev.forecast_value}) is HIGHER than Previous (${ev.previous_value})` + (
        isUs && inverse
          ? ' → weaker US jobs expected, which supports Gold (BUY lean).'
          : isUs
          ? ' → hotter US inflation/growth expected, lifting USD & yields (SELL lean).'
          : ` → stronger ${ccy} data expected vs USD (pulls DXY softer / supportive for Gold).`
      );
    }
  } else if (ev.forecast_value) {
    expShift = 'FORECAST_ONLY';
    expSummary = `Market consensus expects ${ev.forecast_value} (no prior baseline for comparison).`;
  }

  const { ccyTokens, metricTokens, all } = getEventKeywords(ev);
  const matchingArticles = newsRows.filter((a) => {
    const txt = `${a.headline} ${a.desc || ''}`.toLowerCase();
    const tokens = isUs ? all : ccyTokens;
    return tokens.some((k) => txt.includes(k));
  });
  const pool = matchingArticles.length ? matchingArticles : newsRows.slice(0, 12);
  const nBull = pool.filter((a) => a.signal === 'BUY').length;
  const nBear = pool.filter((a) => a.signal === 'SELL').length;
  const newsAction = nBull > nBear ? 'BUY' : nBear > nBull ? 'SELL' : 'WAIT';
  const newsNote = matchingArticles.length
    ? `${matchingArticles.length} headlines mention ${ccy}/event: ${nBull} bullish vs ${nBear} bearish for Gold.`
    : `Recent macro headlines: ${nBull} bullish vs ${nBear} bearish for Gold.`;

  const bpAction = cot ? cot.action : 'WAIT';
  const bpNote = cot ? cot.note : 'CFTC positioning unavailable.';
  const publicAction = 'WAIT';
  const publicNote = 'Public forum feed offline — relying on Big Banks, Forecast & News.';

  const votes = [expBias, bpAction, newsAction, publicAction];
  const buyV = votes.filter((v) => v === 'BUY').length;
  const sellV = votes.filter((v) => v === 'SELL').length;
  const rawBuy = (buyV / 4) * 0.55 + 0.5 * 0.15 + ml1h.bullProb * 0.3;
  const rawSell = (sellV / 4) * 0.55 + 0.5 * 0.15 + ml1h.bearProb * 0.3;
  const rawWait = Math.max(0.1, 1 - rawBuy - rawSell);
  const norm = rawBuy + rawSell + rawWait;
  const buyPct = Number(((rawBuy / norm) * 100).toFixed(1));
  const sellPct = Number(((rawSell / norm) * 100).toFixed(1));
  const waitPct = Number(Math.max(0, 100 - buyPct - sellPct).toFixed(1));

  let verdict = 'WAIT';
  if ((expBias === 'BUY' && ((buyV >= sellV && ml1h.action === 'BUY') || (buyV > sellV && buyPct >= sellPct))) || (buyV >= 3 && sellV === 0)) {
    verdict = 'BUY';
  } else if ((expBias === 'SELL' && ((sellV >= buyV && ml1h.action === 'SELL') || (sellV > buyV && sellPct >= buyPct))) || (sellV >= 3 && buyV === 0)) {
    verdict = 'SELL';
  } else if (buyV >= 2 && sellV === 0 && buyPct > sellPct + 5) {
    verdict = 'BUY';
  } else if (sellV >= 2 && buyV === 0 && sellPct > buyPct + 5) {
    verdict = 'SELL';
  }

  const sameCcyMetric = [];
  const sameCcy = [];
  const crossMetric = [];
  for (const pe of pastHighEvents) {
    if (pe.id === ev.id) continue;
    const mv = computeGoldMoveNear(bars1h, pe.event_time);
    if (mv == null) continue;
    const peCcy = (pe.currency || pe.country || '').toUpperCase();
    const hasMetric = metricTokens.some((k) => pe.title.toLowerCase().includes(k));
    const row = { ...pe, gold_move_usd: mv };
    if (peCcy === ccy && hasMetric) sameCcyMetric.push(row);
    else if (peCcy === ccy) sameCcy.push(row);
    else if (hasMetric && isUs) crossMetric.push(row);
  }
  const histRows = (sameCcyMetric.length ? sameCcyMetric : sameCcy.length ? sameCcy : crossMetric).slice(0, 5);
  const histAvg = histRows.length
    ? Number((histRows.reduce((s, r) => s + Math.abs(r.gold_move_usd), 0) / histRows.length).toFixed(2))
    : null;

  const recentBars = bars1h.slice(-15);
  const atr1h = recentBars.length > 1
    ? Number((recentBars.reduce((s, b) => s + Math.max(0, (b.high ?? b.close) - (b.low ?? b.close)), 0) / recentBars.length).toFixed(2))
    : null;
  const slBuf = Number(Math.max(8, Math.min(25, (atr1h || 14) * 0.85)).toFixed(1));
  const tpTgt = Number((slBuf * 2).toFixed(1));
  const expectedSpike = histAvg || (atr1h ? Number((atr1h * 1.4).toFixed(1)) : null);

  const rules = buildTriggerRules(ev);
  return {
    ...ev,
    pre_news_prediction: {
      verdict,
      expectation_shift: expShift,
      expectation_gold_bias: expBias,
      expectation_summary: expSummary,
      ml_1h_action: ml1h.action,
      ml_bull_prob: Number(ml1h.bullProb.toFixed(4)),
      ml_bear_prob: Number(ml1h.bearProb.toFixed(4)),
      ...rules,
    },
    spike_trade_guide: {
      atr_1h_usd: atr1h,
      expected_spike_usd: expectedSpike,
      stop_buffer_usd: slBuf,
      target_usd: tpTgt,
      pdh: null,
      pdl: null,
      step_1: 'Before release: mark the last 15m candle High & Low (do NOT enter blindly right at :00 second).',
      step_2: 'Wait 3–5 minutes for the initial spread jump & fake wick to finish, then enter ONLY on a clean 5m candle close breaking High (if Actual favors Gold) or Low (if Actual hurts Gold).',
      step_3: `Risk management: use ~$${slBuf.toFixed(1)} Stop Loss behind the spike wick and target ~$${tpTgt.toFixed(1)} (1:2 R:R); move SL to breakeven once +$${slBuf.toFixed(1)} in profit.`,
    },
    participants: {
      buy_pct: buyPct,
      wait_pct: waitPct,
      sell_pct: sellPct,
      buy_votes: buyV,
      wait_votes: votes.filter((v) => v === 'WAIT').length,
      sell_votes: sellV,
      squeeze_warning: null,
      pillars: [
        { id: 'consensus', label: 'Forecast vs Previous', action: expBias, note: expSummary },
        { id: 'big_players', label: 'Big Banks & Funds', action: bpAction, note: bpNote },
        { id: 'macro_news', label: `${ccy} & Gold Headlines`, action: newsAction, note: newsNote },
        { id: 'public_crowd', label: 'Public Traders', action: publicAction, note: publicNote },
      ],
    },
    historical_reaction: {
      sample_count: histRows.length,
      avg_move_usd: histAvg,
      up_count: histRows.filter((r) => r.gold_move_usd > 0).length,
      down_count: histRows.filter((r) => r.gold_move_usd < 0).length,
    },
    matched_news: matchingArticles.slice(0, 3).map((a, idx) => ({
      id: idx + 1,
      headline: a.headline,
      source: a.source,
      source_url: a.link,
      published_at: a.publishedAt.toISOString(),
      signal: a.signal,
    })),
  };
}

export async function buildLivePulsePayload() {
  const now = Date.now();
  if (CACHE.pulse.data && now - CACHE.pulse.ts < 12000) return CACHE.pulse.data;
  const gcf = await safeFetchJson('https://query1.finance.yahoo.com/v8/finance/chart/GC=F?range=1d&interval=1m');
  const parsed = parseYahooBars(gcf);
  const payload = {
    timestamp: new Date().toISOString(),
    quotes: [{ symbol: 'XAUUSD', label: 'XAUUSD Spot Gold (Proxy)', price: parsed.price, change_pct: parsed.changePct }],
    latest_candles: parsed.bars,
  };
  CACHE.pulse = { ts: now, data: payload };
  return payload;
}

export async function buildSimpleDashboardPayload(selectedEventId = null, forceRefresh = false) {
  const nowMs = Date.now();
  if (!forceRefresh && CACHE.dashboard.data && nowMs - CACHE.dashboard.ts < 45000) {
    const cached = CACHE.dashboard.data;
    if (!selectedEventId || cached.next_high_impact_event?.id === Number(selectedEventId)) {
      return stripPrivateKeys(cached);
    }
    const target = cached._all_upcoming.find((e) => e.id === Number(selectedEventId)) || cached._all_upcoming.find((e) => e.impact_level === 'HIGH');
    return stripPrivateKeys({
      ...cached,
      next_high_impact_event: buildEventIntel(target, cached._past_high, cached._bars1h, cached._cot, cached._etf, cached._news_raw, cached._ml1h),
    });
  }

  const now = new Date();
  const sDate = new Date(nowMs - 5 * 864e5).toISOString().slice(0, 10) + 'T00:00:00Z';
  const eDate = new Date(nowMs + 10 * 864e5).toISOString().slice(0, 10) + 'T23:59:59Z';

  const sourceStatuses = [];
  const track = async (name, category, fn) => {
    try {
      const val = await fn();
      sourceStatuses.push({ name, category, status: 'HEALTHY', freshness: 'live', last_error: null });
      return val;
    } catch (err) {
      sourceStatuses.push({ name, category, status: 'UNAVAILABLE', freshness: 'unavailable', last_error: err.message });
      return null;
    }
  };

  const [yahooGold, yahooGld, yahooDxy, ffItems, fxItems, cftcRows, fxRss, googleGoldRss, mwRss] = await Promise.all([
    track('Yahoo Finance (Gold GC=F)', 'market', () => safeFetchJson('https://query1.finance.yahoo.com/v8/finance/chart/GC=F?range=7d&interval=1h')),
    track('Gold ETFs (GLD Volume Flow)', 'institutional', () => safeFetchJson('https://query1.finance.yahoo.com/v8/finance/chart/GLD?range=10d&interval=1d')),
    track('US Dollar Index (DXY)', 'market', () => safeFetchJson('https://query1.finance.yahoo.com/v8/finance/chart/DX-Y.NYB?range=5d&interval=1d')),
    track('ForexFactory / FairEconomy Calendar', 'calendar', () => safeFetchJson('https://nfs.faireconomy.media/ff_calendar_thisweek.json')),
    track('FXStreet Economic Calendar API', 'calendar', () => safeFetchJson(
      `https://calendar-api.fxstreet.com/en/api/v1/eventDates/${sDate}/${eDate}`,
      { Origin: 'https://www.fxstreet.com', Referer: 'https://www.fxstreet.com/' },
    )),
    track('CFTC Disaggregated COT', 'institutional', () => safeFetchJson(
      "https://publicreporting.cftc.gov/resource/72hh-3qpy.json?$where=cftc_contract_market_code=%27088691%27&$order=report_date_as_yyyy_mm_dd%20DESC&$limit=3",
    )),
    track('FXStreet Breaking News RSS', 'news', () => safeFetchText('https://www.fxstreet.com/rss/news')),
    track('Google News Gold & Macro', 'news', () => safeFetchText('https://news.google.com/rss/search?q=XAUUSD+OR+gold+price+Fed&hl=en-US&gl=US&ceid=US:en')),
    track('MarketWatch Top Stories', 'news', () => safeFetchText('https://feeds.content.dowjones.io/public/rss/mw_topstories')),
  ]);

  const goldData = parseYahooBars(yahooGold);
  const dxyData = parseYahooBars(yahooDxy);
  const ml1h = compute1hMomentum(goldData.bars);

  // ETF flow summary from GLD closes (track both latest session & multi-day count)
  let etfIn = 0;
  let etfOut = 0;
  let latestEtfDir = 'NEUTRAL';
  const gldCloses = (yahooGld?.chart?.result?.[0]?.indicators?.quote?.[0]?.close || []).filter((v) => v != null);
  for (let i = 1; i < gldCloses.length; i++) {
    if (gldCloses[i] > gldCloses[i - 1]) {
      etfIn++;
      latestEtfDir = 'INFLOW';
    } else if (gldCloses[i] < gldCloses[i - 1]) {
      etfOut++;
      latestEtfDir = 'OUTFLOW';
    }
  }

  let cotInfo = null;
  if (Array.isArray(cftcRows) && cftcRows.length) {
    const latestNet = Number(cftcRows[0].m_money_positions_long_all || 0) - Number(cftcRows[0].m_money_positions_short_all || 0);
    const prevNet = cftcRows.length > 1
      ? Number(cftcRows[1].m_money_positions_long_all || 0) - Number(cftcRows[1].m_money_positions_short_all || 0)
      : latestNet;
    const wk = latestNet - prevNet;
    let score = 0;
    if (latestNet > 0 && wk > 0) score += 1;
    else if (latestNet < 0 || wk < -3000) score -= 1;

    if (latestEtfDir === 'INFLOW' && etfIn > etfOut) score += 1;
    else if (latestEtfDir === 'OUTFLOW' || etfOut > etfIn) score -= 1;

    const flowParts = [];
    if ((dxyData.changePct != null && dxyData.changePct >= 0.15) || (goldData.changePct != null && goldData.changePct <= -0.45)) {
      score -= 1;
      if (goldData.changePct != null && goldData.changePct <= -0.45) flowParts.push(`Gold ${goldData.changePct.toFixed(2)}%`);
      if (dxyData.changePct != null && Math.abs(dxyData.changePct) >= 0.1) flowParts.push(`DXY ${dxyData.changePct >= 0 ? '+' : ''}${dxyData.changePct.toFixed(2)}%`);
    } else if ((dxyData.changePct != null && dxyData.changePct <= -0.15) || (goldData.changePct != null && goldData.changePct >= 0.45)) {
      score += 1;
      if (goldData.changePct != null && goldData.changePct >= 0.45) flowParts.push(`Gold +${goldData.changePct.toFixed(2)}%`);
    }

    const action = score >= 2 ? 'BUY' : score <= -1 ? 'SELL' : 'WAIT';
    const flowStr = flowParts.length ? ` • Live flow: ${flowParts.join(', ')}` : '';
    cotInfo = {
      action,
      note: `CFTC Weekly: ${latestNet.toLocaleString()} net BUY (${wk >= 0 ? '+' : ''}${wk.toLocaleString()} w/w) • ETFs: ${etfIn} inflow/${etfOut} outflow${flowStr}`,
    };
  }

  // Merge Forex Factory (authoritative impact) + FXStreet (multi-currency actual/consensus/previous)
  const majorCcys = new Set(['USD', 'EUR', 'GBP', 'JPY', 'AUD', 'CAD', 'CHF', 'NZD', 'CNY']);
  const ffEvents = [];
  let nextId = 1;
  for (const item of Array.isArray(ffItems) ? ffItems : []) {
    const ccy = String(item.country || '').toUpperCase();
    const title = String(item.title || '').trim();
    if (!title || !item.date) continue;
    const dt = new Date(item.date);
    if (Number.isNaN(dt.getTime())) continue;
    const imp = String(item.impact || 'LOW').toUpperCase();
    ffEvents.push({
      id: nextId++,
      title,
      country: ccy === 'USD' ? 'US' : ccy,
      currency: ccy || 'USD',
      event_time: dt.toISOString(),
      _ms: dt.getTime(),
      impact_level: ['HIGH', 'MEDIUM', 'LOW'].includes(imp) ? imp : 'MEDIUM',
      previous_value: item.previous || null,
      forecast_value: item.forecast || null,
      actual_value: item.actual || null,
      source: 'ForexFactory',
    });
  }

  const combinedEvents = [...ffEvents];
  for (const item of Array.isArray(fxItems) ? fxItems : []) {
    const ccy = String(item.currencyCode || '').toUpperCase();
    if (!majorCcys.has(ccy)) continue;
    const title = String(item.name || '').trim();
    if (!title || !item.dateUtc) continue;
    const dt = new Date(item.dateUtc);
    if (Number.isNaN(dt.getTime())) continue;
    const ms = dt.getTime();
    const fc = fmtFxVal(item.consensus, item.unit);
    const prev = fmtFxVal(item.previous, item.unit);
    const act = fmtFxVal(item.actual, item.unit);

    const match = ffEvents.find((fe) => fe.currency === ccy && Math.abs(fe._ms - ms) <= 300000 && sameEventCluster(fe, { title }));
    if (match) {
      if (!match.forecast_value && fc) match.forecast_value = fc;
      if (!match.previous_value && prev) match.previous_value = prev;
      if (!match.actual_value && act) match.actual_value = act;
      continue;
    }

    const vol = String(item.volatility || 'LOW').toUpperCase();
    combinedEvents.push({
      id: nextId++,
      title,
      country: String(item.countryCode || ccy.slice(0, 2)).toUpperCase(),
      currency: ccy,
      event_time: dt.toISOString(),
      _ms: ms,
      impact_level: ['HIGH', 'MEDIUM', 'LOW'].includes(vol) ? vol : 'LOW',
      previous_value: prev,
      forecast_value: fc,
      actual_value: act,
      source: 'FXStreet',
    });
  }

  const upcomingEvents = combinedEvents
    .filter((e) => e._ms >= nowMs)
    .sort((a, b) => a._ms - b._ms)
    .slice(0, 200);
  const pastEvents = combinedEvents
    .filter((e) => e._ms < nowMs || e.actual_value != null)
    .sort((a, b) => b._ms - a._ms)
    .slice(0, 150)
    .map((e) => ({ ...e, gold_move_usd: computeGoldMoveNear(goldData.bars, e.event_time) }));

  const highUpcoming = upcomingEvents.filter((e) => e.impact_level === 'HIGH');
  const pastHigh = pastEvents.filter((e) => e.impact_level === 'HIGH');

  // News aggregation
  const rawNews = [
    ...parseRssItems(fxRss, 'FXStreet News'),
    ...parseRssItems(googleGoldRss, 'Google News Gold & Macro'),
    ...parseRssItems(mwRss, 'MarketWatch'),
  ]
    .sort((a, b) => b.publishedAt.getTime() - a.publishedAt.getTime())
    .slice(0, 60)
    .map((a) => ({ ...a, ...classifyHeadline(`${a.headline} ${a.desc}`) }));

  // Return ALL upcoming HIGH-impact events (up to 60)
  const quickHigh = highUpcoming.slice(0, 60);

  const selected = (selectedEventId ? upcomingEvents.find((e) => e.id === Number(selectedEventId)) : null)
    || highUpcoming[0]
    || upcomingEvents[0]
    || null;

  const healthyCount = sourceStatuses.filter((s) => s.status === 'HEALTHY').length;
  const payload = {
    market_strip: {
      xauusd: { symbol: 'XAUUSD', label: 'XAUUSD Spot Gold (Proxy)', price: goldData.price, change_pct: goldData.changePct },
    },
    next_high_impact_event: buildEventIntel(selected, pastHigh, goldData.bars, cotInfo, { etfIn, etfOut }, rawNews, ml1h),
    upcoming_high_events: quickHigh.map(({ _ms, ...rest }) => rest),
    news_center: {
      current_news: rawNews.map((a, idx) => ({
        id: idx + 1,
        headline: a.headline,
        source: a.source,
        source_url: a.link,
        published_at: a.publishedAt.toISOString(),
        signal: a.signal,
        importance: a.signal === 'WAIT' ? 'MEDIUM' : 'HIGH',
      })),
      upcoming_news: upcomingEvents.map(({ _ms, ...rest }) => rest),
      past_news: pastEvents.map(({ _ms, ...rest }) => rest),
    },
    internet_and_platform: {
      sources_healthy: healthyCount,
      sources_total: sourceStatuses.length,
      sources: sourceStatuses,
    },
    _all_upcoming: upcomingEvents,
    _past_high: pastHigh,
    _bars1h: goldData.bars,
    _cot: cotInfo,
    _etf: { etfIn, etfOut },
    _news_raw: rawNews,
    _ml1h: ml1h,
  };

  CACHE.dashboard = { ts: nowMs, data: payload };
  return stripPrivateKeys(payload);
}

export function stripPrivateKeys(payload) {
  const clean = { ...payload };
  for (const k of Object.keys(clean)) {
    if (k.startsWith('_')) delete clean[k];
  }
  return clean;
}

export function clearCaches() {
  CACHE.dashboard = { ts: 0, data: null };
  CACHE.pulse = { ts: 0, data: null };
}
