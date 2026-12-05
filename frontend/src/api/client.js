/**
 * Centralized API Client for Stock Intelligence FastAPI Backend.
 * Single network boundary: no fetch() calls should live inside React components.
 */

export class ApiError extends Error {
  constructor(message, { status = 0, isAborted = false } = {}) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.isAborted = isAborted;
  }
}

const API_PREFIX = '/api';

function getAuthHeaders() {
  const headers = { Accept: 'application/json' };
  try {
    const token = window.localStorage?.getItem('nivmantra_token');
    if (token) {
      headers.Authorization = `Bearer ${token}`;
    }
  } catch {
    // Ignore storage access errors in restricted contexts
  }
  return headers;
}

async function requestJson(path, { method = 'GET', body = null, signal } = {}) {
  const options = {
    method,
    headers: getAuthHeaders(),
    signal,
  };

  if (body !== null) {
    options.headers['Content-Type'] = 'application/json';
    options.body = JSON.stringify(body);
  }

  let response;
  try {
    response = await fetch(`${API_PREFIX}${path}`, options);
  } catch (err) {
    if (err && err.name === 'AbortError') {
      throw new ApiError('Request cancelled.', { isAborted: true });
    }
    throw new ApiError(
      err?.message || 'Network error reaching FastAPI backend on port 8000.',
      { status: 0 }
    );
  }

  let json = null;
  try {
    json = await response.json();
  } catch {
    json = null;
  }

  if (!response.ok) {
    const detail = json?.detail || `HTTP ${response.status}`;
    throw new ApiError(detail, { status: response.status });
  }

  return json;
}

// ---- Auth (consistent with NivMantra) ----

export async function signupUser(email, password, fullName, { signal } = {}) {
  return requestJson('/auth/signup', {
    method: 'POST',
    body: { email, password, full_name: fullName },
    signal,
  });
}

export async function loginUser(email, password, { signal } = {}) {
  return requestJson('/auth/login', {
    method: 'POST',
    body: { email, password },
    signal,
  });
}

export async function fetchMe({ signal } = {}) {
  return requestJson('/auth/me', { signal });
}

// ---- Core Stock Analysis ----

export async function fetchStockAnalysis(ticker, { signal } = {}) {
  const clean = String(ticker || '').trim().toUpperCase();
  if (!clean) {
    throw new ApiError('Ticker symbol cannot be empty.', { status: 400 });
  }
  const json = await requestJson(`/stock/${encodeURIComponent(clean)}`, { signal });
  if (!json?.success || !json?.data) {
    throw new ApiError(json?.detail || 'Malformed analysis response.');
  }
  return json.data;
}

export async function fetchStockHistory(ticker, limit = 10, { signal } = {}) {
  const clean = String(ticker || '').trim().toUpperCase();
  return requestJson(`/stock/${encodeURIComponent(clean)}/history?limit=${limit}`, { signal });
}

export async function fetchMethodology({ signal } = {}) {
  return requestJson('/methodology', { signal });
}

export async function fetchPopularStocks({ signal } = {}) {
  return requestJson('/popular', { signal });
}

// ---- Watchlist, Compare & Screener ----

export async function fetchWatchlist({ signal } = {}) {
  return requestJson('/watchlist', { signal });
}

export async function addWatchlistTicker(ticker, notes = null, { signal } = {}) {
  return requestJson('/watchlist', {
    method: 'POST',
    body: { ticker, notes },
    signal,
  });
}

export async function removeWatchlistTicker(ticker, { signal } = {}) {
  return requestJson(`/watchlist/${encodeURIComponent(ticker)}`, {
    method: 'DELETE',
    signal,
  });
}

export async function compareTickers(tickers, { signal } = {}) {
  const joined = Array.isArray(tickers) ? tickers.join(',') : String(tickers || '');
  return requestJson(`/compare?tickers=${encodeURIComponent(joined)}`, { signal });
}

export async function runScreener(filters = {}, { signal } = {}) {
  return requestJson('/screener', {
    method: 'POST',
    body: filters,
    signal,
  });
}

// ---- NivMantra Portfolio Scoring ----

export async function fetchScoredPortfolio({ signal } = {}) {
  return requestJson('/portfolio/scored', { signal });
}

export async function upsertPortfolioHolding(holding, { signal } = {}) {
  return requestJson('/portfolio/holdings', {
    method: 'POST',
    body: holding,
    signal,
  });
}

export async function deletePortfolioHolding(holdingId, { signal } = {}) {
  return requestJson(`/portfolio/holdings/${holdingId}`, {
    method: 'DELETE',
    signal,
  });
}

// ---- Alerts ----

export async function fetchAlerts({ signal } = {}) {
  return requestJson('/alerts', { signal });
}

export async function createAlertRule(rule, { signal } = {}) {
  return requestJson('/alerts', {
    method: 'POST',
    body: rule,
    signal,
  });
}

export async function deleteAlertRule(ruleId, { signal } = {}) {
  return requestJson(`/alerts/${ruleId}`, {
    method: 'DELETE',
    signal,
  });
}

export async function evaluateAlerts({ signal } = {}) {
  return requestJson('/alerts/evaluate', {
    method: 'POST',
    signal,
  });
}

// ---- Backtest & Health ----

export async function fetchBacktests(limit = 5, { signal } = {}) {
  return requestJson(`/backtest?limit=${limit}`, { signal });
}

export async function runNifty500Backtest(params = {}, { signal } = {}) {
  const json = await requestJson('/backtest', {
    method: 'POST',
    body: params,
    signal,
  });
  if (!json?.success || !json?.data) {
    throw new ApiError(json?.detail || 'Backtest failed.');
  }
  return json.data;
}

export async function fetchHealth({ signal } = {}) {
  return requestJson('/health', { signal });
}
