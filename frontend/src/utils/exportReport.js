/**
 * CSV Report Export Utilities (RFC-4180 compliant).
 */

function escapeCsvCell(value) {
  if (value === null || value === undefined) return '';
  const str = String(value);
  if (/[",\n\r]/.test(str)) {
    return `"${str.replace(/"/g, '""')}"`;
  }
  return str;
}

export function buildCsvString(headers, rows) {
  const headerLine = headers.map(escapeCsvCell).join(',');
  const bodyLines = rows.map((row) => row.map(escapeCsvCell).join(','));
  return [headerLine, ...bodyLines].join('\r\n');
}

export function downloadCsv(filename, headers, rows) {
  const csv = buildCsvString(headers, rows);
  const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = filename;
  anchor.style.display = 'none';
  document.body.appendChild(anchor);
  anchor.click();
  document.body.removeChild(anchor);
  URL.revokeObjectURL(url);
}

export function exportStockAnalysisCsv(data) {
  if (!data) return;
  const scores = data.quant_scores || {};
  const tech = data.technicals || {};
  const fund = data.fundamentals || {};
  const deriv = data.derivatives_and_flows || {};
  const ref = data.reference_levels || {};
  const asOf = data.data_as_of || {};

  const headers = ['Category', 'Metric', 'Value', 'Data As Of', 'Source'];
  const rows = [
    ['Summary', 'Ticker', data.ticker, asOf.price_ohlcv?.as_of || '', asOf.price_ohlcv?.source || ''],
    ['Summary', 'CMP (INR)', data.cmp, asOf.price_ohlcv?.as_of || '', asOf.price_ohlcv?.source || ''],
    ['Summary', 'Setup Score', scores.overall ?? 'Data unavailable', '', 'backend'],
    ['Summary', 'Setup Label', scores.setup_label || '', '', 'backend'],
    ['Summary', 'Confidence %', scores.confidence?.score_pct ?? 0, '', 'backend'],
    ['Technicals', 'EMA 50', tech.ema50 ?? 'Data unavailable', asOf.ema50?.as_of || '', asOf.ema50?.source || ''],
    ['Technicals', 'EMA 200', tech.ema200 ?? 'Data unavailable', asOf.ema200?.as_of || '', asOf.ema200?.source || ''],
    ['Technicals', 'RSI (14)', tech.rsi ?? 'Data unavailable', asOf.rsi?.as_of || '', asOf.rsi?.source || ''],
    ['Technicals', 'ATR (14)', tech.atr_14 ?? 'Data unavailable', asOf.atr_14?.as_of || '', asOf.atr_14?.source || ''],
    ['Fundamentals', 'P/E Ratio', fund.pe_ratio ?? 'Data unavailable', asOf.pe_ratio?.as_of || '', asOf.pe_ratio?.source || ''],
    ['Fundamentals', 'ROE %', fund.roe_pct ?? 'Data unavailable', asOf.roe_pct?.as_of || '', asOf.roe_pct?.source || ''],
    ['Fundamentals', 'ROCE %', fund.roce_pct ?? 'Data unavailable', asOf.roce_pct?.as_of || '', asOf.roce_pct?.source || ''],
    ['Fundamentals', 'Debt/Equity', fund.debt_to_equity ?? 'Data unavailable', asOf.debt_to_equity?.as_of || '', asOf.debt_to_equity?.source || ''],
    ['Fundamentals', 'Promoter Pledge %', fund.promoter_pledge_pct ?? 'Data unavailable', asOf.promoter_pledge_pct?.as_of || '', asOf.promoter_pledge_pct?.source || ''],
    ['Derivatives', 'India VIX', deriv.india_vix ?? 'Data unavailable', asOf.india_vix?.as_of || '', asOf.india_vix?.source || ''],
    ['Derivatives', 'PCR', deriv.pcr ?? 'Data unavailable', asOf.pcr?.as_of || '', asOf.pcr?.source || ''],
    ['Derivatives', 'NSE Delivery %', deriv.delivery_pct ?? 'Data unavailable', asOf.delivery_pct?.as_of || '', asOf.delivery_pct?.source || ''],
    ['Reference Levels', 'Support Zone', ref.entry_range || 'Data unavailable', '', 'backend'],
    ['Reference Levels', 'Invalidation (Stop)', ref.stop_loss ?? 'Data unavailable', '', 'backend'],
    ['Reference Levels', 'Target 1', ref.target_1 ?? 'Data unavailable', '', 'backend'],
    ['Reference Levels', 'Target 2', ref.target_2 ?? 'Data unavailable', '', 'backend'],
    ['Reference Levels', 'Computed R:R', ref.risk_reward || 'Data unavailable', '', 'backend'],
  ];

  downloadCsv(`${data.ticker}_stock_intelligence.csv`, headers, rows);
}
