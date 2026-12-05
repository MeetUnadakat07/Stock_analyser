import React, { useCallback, useEffect, useRef, useState } from 'react';
import { fetchMe } from '../api/client.js';
import AuthModal from '../components/AuthModal.jsx';
import CandlestickChart from '../components/CandlestickChart.jsx';
import InsightsTabsPanel from '../components/InsightsTabsPanel.jsx';
import { EmptyPanel, ErrorPanel } from '../components/PanelState.jsx';
import PositionSizer from '../components/PositionSizer.jsx';
import ScenarioCards from '../components/ScenarioCards.jsx';
import ScoreGauge from '../components/ScoreGauge.jsx';
import SearchBar from '../components/SearchBar.jsx';
import StockHeader from '../components/StockHeader.jsx';
import Toast from '../components/Toast.jsx';
import TradePlanCard from '../components/TradePlanCard.jsx';
import VerdictCard from '../components/VerdictCard.jsx';
import { useBacktester, useMethodology, useStockAnalysis } from '../hooks/useStockAnalysis.js';
import { exportStockAnalysisCsv } from '../utils/exportReport.js';
import { formatINR } from '../utils/formatters.js';

export default function StockIntelligencePage({ initialTicker = 'RELIANCE' }) {
  const { ticker, data, loading, error, analyze } = useStockAnalysis(initialTicker);
  const { methodology, loading: methodologyLoading } = useMethodology();
  const backtestState = useBacktester();

  const [activeTab, setActiveTab] = useState('technical');
  const [compareList, setCompareList] = useState(['RELIANCE', 'TCS', 'INFY']);
  const [currentUser, setCurrentUser] = useState(null);
  const [authModal, setAuthModal] = useState(null);
  const [toastMsg, setToastMsg] = useState('');
  const [toastVisible, setToastVisible] = useState(false);
  const toastTimerRef = useRef(null);

  useEffect(() => {
    try {
      const token = window.localStorage?.getItem('nivmantra_token');
      const rawUser = window.localStorage?.getItem('nivmantra_user');
      if (token && rawUser) {
        setCurrentUser(JSON.parse(rawUser));
        fetchMe()
          .then((res) => {
            if (res?.success && res.user) setCurrentUser(res.user);
          })
          .catch(() => {});
      }
    } catch {
      // Ignore storage errors
    }
  }, []);

  const showToast = useCallback((msg) => {
    setToastMsg(msg);
    setToastVisible(true);
    if (toastTimerRef.current) {
      clearTimeout(toastTimerRef.current);
    }
    toastTimerRef.current = setTimeout(() => setToastVisible(false), 2500);
  }, []);

  const handleSearch = useCallback(
    async (nextTicker) => {
      const res = await analyze(nextTicker);
      if (res) {
        if (Array.isArray(res.triggered_alerts) && res.triggered_alerts.length > 0) {
          showToast(`Loaded ${res.ticker} · ${res.triggered_alerts.length} alert(s) triggered!`);
        } else {
          showToast(`Loaded analysis for ${res.ticker}`);
        }
      }
    },
    [analyze, showToast]
  );

  const handleCopyLevels = useCallback(() => {
    if (!data) return;
    const ref = data.reference_levels || {};
    const scores = data.quant_scores || {};
    const text = `=== STOCK INTELLIGENCE · INDIA (EDUCATIONAL) ===
Security: ${data.ticker} (${data.company_name})
CMP: ${formatINR(data.cmp)} | As of: ${data.data_as_of?.price_ohlcv?.as_of || 'N/A'}
Setup Score: ${scores.overall ?? 'N/A'}/100 (${scores.setup_label})
Confidence: ${scores.confidence?.score_pct ?? 0}% (${scores.confidence?.factors_available ?? 0}/${scores.confidence?.factors_total ?? 0} factors)
Reference Support Zone: ${ref.entry_range || 'Data unavailable'}
Reference Invalidation: ${ref.stop_loss_display || 'Data unavailable'}
Reference Target 1: ${ref.target_1_display || 'Data unavailable'}
Reference Target 2: ${ref.target_2_display || 'Data unavailable'}
Computed R:R (T2): ${ref.risk_reward || 'Data unavailable'}
Note: Educational reference levels only. Not investment advice.`;

    if (navigator.clipboard?.writeText) {
      navigator.clipboard.writeText(text).then(
        () => showToast('Reference levels copied!'),
        () => showToast('Copy failed.')
      );
    } else {
      showToast('Clipboard API unavailable.');
    }
  }, [data, showToast]);

  const handleExportCsv = useCallback(() => {
    if (!data) return;
    exportStockAnalysisCsv(data);
    showToast(`Exported ${data.ticker}_stock_intelligence.csv`);
  }, [data, showToast]);

  const handleLogout = useCallback(() => {
    try {
      window.localStorage.removeItem('nivmantra_token');
      window.localStorage.removeItem('nivmantra_user');
    } catch {
      // ignore
    }
    setCurrentUser(null);
    showToast('Signed out.');
  }, [showToast]);

  const connectionStatus = loading
    ? 'loading'
    : error
    ? 'error'
    : data
    ? 'live'
    : 'idle';

  const authKey = currentUser?.id || 'demo_user_101';

  return (
    <div className="max-w-[1400px] mx-auto px-3 sm:px-5 py-5 flex flex-col gap-5">
      {/* Visible Educational Disclaimer */}
      <div className="rounded-xl border border-amber-500/30 bg-amber-500/10 px-4 py-2.5 text-xs text-amber-100 flex flex-wrap items-center justify-between gap-3">
        <span>
          <strong>Educational Tool Only:</strong> Setup scores and reference levels are derived purely
          from historical price action and available public ratios. Not SEBI-registered financial advice.
          No probability or win rate is claimed.
        </span>
        <button
          type="button"
          onClick={() => setActiveTab('methodology')}
          className="no-print rounded-full border border-amber-400/40 bg-[#181826] px-3 py-1 text-xs font-bold text-amber-200 hover:border-amber-300 focus:outline-none focus:ring-2 focus:ring-amber-400 cursor-pointer"
        >
          Methodology &amp; Limitations
        </button>
      </div>

      <div className="no-print">
        <SearchBar
          activeTicker={ticker}
          onSearch={handleSearch}
          loading={loading}
          status={connectionStatus}
        />
      </div>

      {error && (
        <ErrorPanel
          message={`Unable to fetch analysis for "${ticker}" (${error}). Ensure the FastAPI backend is running on port 8000.`}
          onRetry={() => handleSearch(ticker)}
        />
      )}

      {!loading && !error && !data ? (
        <EmptyPanel />
      ) : (
        <>
          <StockHeader
            data={data}
            loading={loading}
            onCopy={handleCopyLevels}
            onExportCsv={handleExportCsv}
            currentUser={currentUser}
            onOpenAuth={setAuthModal}
            onLogout={handleLogout}
          />

          <ScoreGauge data={data} loading={loading} />

          <CandlestickChart data={data} loading={loading} />

          <InsightsTabsPanel
            activeTab={activeTab}
            onSelectTab={setActiveTab}
            data={data}
            loading={loading}
            methodology={methodology}
            methodologyLoading={methodologyLoading}
            backtestState={backtestState}
            onSelectTicker={(sym) => {
              handleSearch(sym);
              setActiveTab('technical');
            }}
            compareList={compareList}
            onCompareTickers={(list) => {
              setCompareList(list);
              setActiveTab('compare');
            }}
            authKey={authKey}
          />

          <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
            <div className="lg:col-span-8">
              <TradePlanCard data={data} loading={loading} onCopy={handleCopyLevels}>
                <ScenarioCards volatilityRanges={data?.volatility_ranges} loading={loading} />
              </TradePlanCard>
            </div>
            <div className="lg:col-span-4">
              <PositionSizer data={data} loading={loading} />
            </div>
          </div>

          <VerdictCard data={data} loading={loading} />
        </>
      )}

      <footer className="border-t border-white/10 pt-4 pb-2 flex flex-wrap items-center justify-between gap-3 text-[11px] text-slate-500">
        <span>STOCK INTELLIGENCE · INDIA (NSE / BSE) • BACKEND SINGLE SOURCE OF TRUTH</span>
        <span>DISCLAIMER: EDUCATIONAL RESEARCH TOOL ONLY. NOT SEBI-REGISTERED ADVICE.</span>
        <span className="font-mono">REACT + TAILWIND UI</span>
      </footer>

      {authModal && (
        <AuthModal
          mode={authModal}
          onClose={() => setAuthModal(null)}
          onSwitchMode={setAuthModal}
          onSuccess={(user) => {
            setCurrentUser(user);
            setAuthModal(null);
            showToast(`Signed in as ${user.name || user.email}`);
          }}
        />
      )}

      <Toast message={toastMsg} visible={toastVisible} />
    </div>
  );
}
