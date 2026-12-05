/**
 * Pure presentation formatters (no scoring or indicator computation).
 */

export const UNAVAILABLE_TEXT = 'Data unavailable';

export function formatINR(value) {
  if (value === undefined || value === null || value === '' || Number.isNaN(Number(value))) {
    return UNAVAILABLE_TEXT;
  }
  const num = Number(value);
  const sign = num < 0 ? '-' : '';
  return `${sign}₹${Math.abs(num).toLocaleString('en-IN', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

export function formatMetric(value, suffix = '') {
  if (value === undefined || value === null || value === '') {
    return UNAVAILABLE_TEXT;
  }
  return `${value}${suffix}`;
}

export function formatAsOf(meta) {
  if (!meta || !meta.as_of) {
    return UNAVAILABLE_TEXT;
  }
  return meta.cached ? `${meta.as_of} (cached)` : meta.as_of;
}

export function getSetupTone(setupLabel = '') {
  const label = String(setupLabel).toUpperCase();
  if (label.includes('FAVORABLE') && !label.includes('UNFAVORABLE')) {
    return {
      tone: 'positive',
      badgeClass: 'bg-emerald-500/15 text-emerald-400 border-emerald-500/40',
      borderClass: 'border-emerald-500/35',
    };
  }
  if (label.includes('CONSTRUCTIVE')) {
    return {
      tone: 'positive',
      badgeClass: 'bg-emerald-500/15 text-emerald-400 border-emerald-500/40',
      borderClass: 'border-emerald-500/35',
    };
  }
  if (label.includes('UNFAVORABLE') || label.includes('CAUTIOUS')) {
    return {
      tone: 'negative',
      badgeClass: 'bg-rose-500/15 text-rose-400 border-rose-500/40',
      borderClass: 'border-rose-500/35',
    };
  }
  return {
    tone: 'neutral',
    badgeClass: 'bg-amber-500/15 text-amber-300 border-amber-500/40',
    borderClass: 'border-white/10',
  };
}
