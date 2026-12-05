import { useCallback, useEffect, useRef, useState } from 'react';
import {
  fetchBacktests,
  fetchMethodology,
  fetchStockAnalysis,
  runNifty500Backtest,
} from '../api/client.js';

export function useStockAnalysis(initialTicker = 'RELIANCE') {
  const [ticker, setTicker] = useState(initialTicker);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(Boolean(initialTicker));
  const [error, setError] = useState(null);
  const abortRef = useRef(null);

  const analyze = useCallback(async (nextTicker) => {
    const target = String(nextTicker || '').trim().toUpperCase();
    if (!target) {
      setData(null);
      setError(null);
      setLoading(false);
      return null;
    }

    if (abortRef.current) {
      abortRef.current.abort();
    }
    const controller = new AbortController();
    abortRef.current = controller;

    setTicker(target);
    setLoading(true);
    setError(null);

    try {
      const result = await fetchStockAnalysis(target, { signal: controller.signal });
      setData(result);
      setLoading(false);
      return result;
    } catch (err) {
      if (err?.isAborted) {
        return null;
      }
      setData(null);
      setError(err?.message || 'Unable to fetch analysis from backend.');
      setLoading(false);
      return null;
    }
  }, []);

  useEffect(() => {
    if (initialTicker) {
      analyze(initialTicker);
    }
    return () => {
      if (abortRef.current) {
        abortRef.current.abort();
      }
    };
  }, [initialTicker, analyze]);

  return { ticker, data, loading, error, analyze };
}

export function useMethodology() {
  const [methodology, setMethodology] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    fetchMethodology({ signal: controller.signal })
      .then((res) => {
        setMethodology(res);
        setError(null);
      })
      .catch((err) => {
        if (!err?.isAborted) {
          setError(err?.message || 'Unable to load methodology.');
        }
      })
      .finally(() => setLoading(false));

    return () => controller.abort();
  }, []);

  return { methodology, loading, error };
}

export function useBacktester() {
  const [backtest, setBacktest] = useState(null);
  const [statusLabel, setStatusLabel] = useState('NO RUN LOADED');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const abortRef = useRef(null);

  useEffect(() => {
    const controller = new AbortController();
    fetchBacktests(1, { signal: controller.signal })
      .then((res) => {
        if (res?.success && Array.isArray(res.runs) && res.runs.length > 0) {
          const latest = res.runs[0];
          setBacktest(latest.data);
          setStatusLabel(`STORED RUN #${latest.run_id} (${latest.created_at})`);
        }
      })
      .catch(() => {
        // Optional initial fetch
      });
    return () => controller.abort();
  }, []);

  const execute = useCallback(async ({ years = 5, maxSymbols = null } = {}) => {
    if (abortRef.current) {
      abortRef.current.abort();
    }
    const controller = new AbortController();
    abortRef.current = controller;

    setLoading(true);
    setError(null);
    setStatusLabel('RUNNING...');

    try {
      const res = await runNifty500Backtest(
        { years, max_symbols: maxSymbols },
        { signal: controller.signal }
      );
      setBacktest(res);
      const runId = res?.persistence?.run_id;
      setStatusLabel(runId ? `SAVED RUN #${runId}` : 'COMPLETED');
      return res;
    } catch (err) {
      if (!err?.isAborted) {
        setError(err?.message || 'Backtest execution failed.');
        setStatusLabel('ERROR');
      }
      return null;
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    return () => {
      if (abortRef.current) {
        abortRef.current.abort();
      }
    };
  }, []);

  return { backtest, statusLabel, loading, error, execute };
}
