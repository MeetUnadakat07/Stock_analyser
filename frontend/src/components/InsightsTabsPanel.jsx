import React from 'react';
import { formatAsOf } from '../utils/formatters.js';
import AlertsPanel from './AlertsPanel.jsx';
import BacktestPanel from './BacktestPanel.jsx';
import ComparisonView from './ComparisonView.jsx';
import FundamentalsTable from './FundamentalsTable.jsx';
import { EmptyPanel, LoadingPanel, UnavailableValue } from './PanelState.jsx';
import PortfolioPanel from './PortfolioPanel.jsx';
import ScreenerPanel from './ScreenerPanel.jsx';
import TechnicalPanel from './TechnicalPanel.jsx';
import WatchlistPanel from './WatchlistPanel.jsx';

const TABS = [
  { id: 'technical', label: 'Technical (OHLCV + SMC)' },
  { id: 'fundamentals', label: 'Fundamentals & Peers' },
  { id: 'derivatives', label: 'Derivatives & Flows' },
  { id: 'governance', label: 'Risk Flags & Attribution' },
  { id: 'watchlist', label: 'Watchlist' },
  { id: 'compare', label: 'Compare' },
  { id: 'screener', label: 'Screener' },
  { id: 'portfolio', label: 'NivMantra Portfolio' },
  { id: 'alerts', label: 'Alerts' },
  { id: 'backtest', label: 'Nifty 500 Backtest' },
  { id: 'methodology', label: 'Methodology' },
];

export default function InsightsTabsPanel({
  activeTab,
  onSelectTab,
  data,
  loading,
  methodology,
  methodologyLoading,
  backtestState,
  onSelectTicker,
  compareList,
  onCompareTickers,
  authKey,
}) {
  const deriv = data?.derivatives_and_flows || {};
  const fund = data?.fundamentals || {};
  const asOfMap = data?.data_as_of || {};
  const scores = data?.quant_scores || {};
  const rf = data?.risk_flags || {};
  const expl = scores.explainability || {};

  return (
    <section aria-label="Detailed Analysis Tabs" className="glass-panel overflow-hidden">
      <div
        role="tablist"
        aria-label="Analysis categories"
        className="no-print flex overflow-x-auto border-b border-white/10 bg-[#12121a]/95"
      >
        {TABS.map((tab) => {
          const isActive = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              role="tab"
              aria-selected={isActive}
              onClick={() => onSelectTab(tab.id)}
              className={`relative px-4 py-3 text-xs font-semibold whitespace-nowrap transition focus:outline-none focus:ring-2 focus:ring-inset focus:ring-amber-400 cursor-pointer ${
                isActive ? 'text-white bg-white/3' : 'text-slate-400 hover:text-white hover:bg-white/2'
              }`}
            >
              <span>{tab.label}</span>
              {isActive && (
                <span className="absolute inset-x-0 bottom-0 h-0.5 bg-amber-400 shadow-[0_0_10px_#ff9933]" />
              )}
            </button>
          );
        })}
      </div>

      <div className="p-5 sm:p-6">
        {activeTab === 'technical' && <TechnicalPanel data={data} loading={loading} />}

        {activeTab === 'fundamentals' && <FundamentalsTable data={data} loading={loading} />}

        {activeTab === 'derivatives' && (
          loading && !data ? (
            <LoadingPanel message="Loading derivatives & flow feeds..." />
          ) : !data ? (
            <EmptyPanel title="No derivatives data" description="Search for a ticker above to inspect India VIX, PCR, and NSE delivery %." />
          ) : (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
              <div className="glass-card p-5">
                <div className="flex items-center justify-between gap-2 mb-3">
                  <h3 className="text-sm font-bold text-white">NSE Derivatives &amp; India VIX</h3>
                  <span className="rounded-full border border-sky-500/30 bg-sky-500/15 px-2.5 py-0.5 text-[10px] font-bold text-sky-300">
                    PLUGGABLE PROVIDERS
                  </span>
                </div>
                <ul className="space-y-2.5 text-xs text-slate-300">
                  <li>
                    <strong className="text-white">India VIX:</strong>{' '}
                    {deriv.india_vix !== null && deriv.india_vix !== undefined ? (
                      <span>
                        <strong className="font-mono text-white">{deriv.india_vix}</strong> (As of:{' '}
                        {formatAsOf(asOfMap.india_vix)} · {asOfMap.india_vix?.source})
                      </span>
                    ) : (
                      <UnavailableValue />
                    )}
                  </li>
                  <li>
                    <strong className="text-white">Put-Call Ratio (PCR):</strong>{' '}
                    {deriv.pcr !== null && deriv.pcr !== undefined ? (
                      <span>
                        <strong className="font-mono text-white">{deriv.pcr}</strong> (As of:{' '}
                        {formatAsOf(asOfMap.pcr)} · {asOfMap.pcr?.source})
                      </span>
                    ) : (
                      <span>
                        <UnavailableValue /> — {asOfMap.pcr?.note || 'No derivatives provider configured.'}
                      </span>
                    )}
                  </li>
                </ul>
              </div>

              <div className="glass-card p-5">
                <div className="flex items-center justify-between gap-2 mb-3">
                  <h3 className="text-sm font-bold text-white">Delivery Volume &amp; Terms Compliance</h3>
                  <span className="rounded-full border border-white/10 bg-white/5 px-2.5 py-0.5 text-[10px] font-bold text-slate-400">
                    STATUS
                  </span>
                </div>
                <ul className="space-y-2.5 text-xs text-slate-300">
                  <li>
                    <strong className="text-white">NSE Delivery %:</strong>{' '}
                    {deriv.delivery_pct !== null && deriv.delivery_pct !== undefined ? (
                      <span>
                        <strong className="font-mono text-white">{deriv.delivery_pct}%</strong> (As of:{' '}
                        {formatAsOf(asOfMap.delivery_pct)} · {asOfMap.delivery_pct?.source})
                      </span>
                    ) : (
                      <span>
                        <UnavailableValue /> — {asOfMap.delivery_pct?.note || 'NSE Terms / WAF restriction.'}
                      </span>
                    )}
                  </li>
                  <li>
                    <strong className="text-white">Sentiment Pillar Impact:</strong>{' '}
                    {scores.sentiment !== null && scores.sentiment !== undefined
                      ? `Active score ${scores.sentiment}/100.`
                      : 'Excluded (0% effective weight) until PCR or Delivery % is available.'}
                  </li>
                </ul>
              </div>
            </div>
          )
        )}

        {activeTab === 'governance' && (
          loading && !data ? (
            <LoadingPanel message="Evaluating risk flags and factor attribution..." />
          ) : !data ? (
            <EmptyPanel title="No governance or risk flags" description="Analyze a stock above to inspect promoter pledge, rising debt, liquidity, and earnings checks." />
          ) : (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
              <div className="glass-card p-5">
                <div className="flex items-center justify-between gap-2 mb-3">
                  <h3 className="text-sm font-bold text-white">Automated Risk Flags</h3>
                  <span className="rounded-full border border-amber-500/30 bg-amber-500/15 px-2.5 py-0.5 text-[10px] font-bold text-amber-300">
                    {rf.active_count ?? 0} ACTIVE · {rf.verified_count ?? 0}/{rf.total_checks ?? 4} VERIFIED
                  </span>
                </div>
                <ul className="space-y-2.5 text-xs text-slate-300">
                  {(rf.flags || []).map((flag) => {
                    const cls =
                      flag.status === 'HIGH'
                        ? 'bg-rose-500/15 text-rose-300 border-rose-500/30'
                        : flag.status === 'MEDIUM'
                        ? 'bg-amber-500/15 text-amber-300 border-amber-500/30'
                        : flag.status === 'CLEAR'
                        ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30'
                        : 'bg-white/5 text-slate-400 border-white/10';
                    return (
                      <li key={flag.id}>
                        <strong className="text-white">{flag.title}:</strong>{' '}
                        <span className={`inline-block rounded-full border px-2 py-0.5 text-[10px] font-bold mr-1 ${cls}`}>
                          {flag.status}
                        </span>
                        {flag.detail}
                      </li>
                    );
                  })}
                </ul>
              </div>

              <div className="glass-card p-5">
                <div className="flex items-center justify-between gap-2 mb-3">
                  <h3 className="text-sm font-bold text-white">Factor-Level Score Attribution</h3>
                  <span className="rounded-full border border-sky-500/30 bg-sky-500/15 px-2.5 py-0.5 text-[10px] font-bold text-sky-300">
                    VS NEUTRAL 50
                  </span>
                </div>
                <ul className="space-y-2 text-xs text-slate-300">
                  {(expl.raised_by || []).map((f) => (
                    <li key={f.key}>
                      <span className="inline-block rounded-full border border-emerald-500/30 bg-emerald-500/15 px-2 py-0.5 font-mono text-[10px] font-bold text-emerald-300 mr-1.5">
                        +{f.weighted_delta}
                      </span>
                      <strong className="text-white">{f.label}</strong> (val: {f.raw_value ?? 'N/A'}, score {f.factor_score}/100)
                    </li>
                  ))}
                  {(expl.lowered_by || []).map((f) => (
                    <li key={f.key}>
                      <span className="inline-block rounded-full border border-rose-500/30 bg-rose-500/15 px-2 py-0.5 font-mono text-[10px] font-bold text-rose-300 mr-1.5">
                        {f.weighted_delta}
                      </span>
                      <strong className="text-white">{f.label}</strong> (val: {f.raw_value ?? 'N/A'}, score {f.factor_score}/100)
                    </li>
                  ))}
                  <li className="pt-1 text-slate-400">
                    <strong className="text-slate-200">Excluded (unavailable):</strong>{' '}
                    {(expl.excluded || []).length ? expl.excluded.join(', ') : 'None'}
                  </li>
                </ul>
              </div>

              <div className="glass-card p-5 lg:col-span-2">
                <div className="flex items-center justify-between gap-2 mb-3">
                  <h3 className="text-sm font-bold text-white">Promoter Shareholding &amp; Data Limitations</h3>
                  <span className="rounded-full border border-white/10 bg-white/5 px-2.5 py-0.5 text-[10px] font-bold text-slate-400">
                    REG-31
                  </span>
                </div>
                <ul className="space-y-2 text-xs text-slate-300">
                  <li>
                    <strong className="text-white">Promoter Holding %:</strong>{' '}
                    {fund.promoter_holding_pct !== null && fund.promoter_holding_pct !== undefined
                      ? `${fund.promoter_holding_pct}% (As of: ${formatAsOf(asOfMap.promoter_holding_pct)} · ${asOfMap.promoter_holding_pct?.source || 'feed'})`
                      : <UnavailableValue label={`Data unavailable — ${asOfMap.promoter_holding_pct?.note || 'Unavailable'}`} />}
                  </li>
                  <li>
                    <strong className="text-white">Promoter Pledge %:</strong>{' '}
                    {fund.promoter_pledge_pct !== null && fund.promoter_pledge_pct !== undefined
                      ? `${fund.promoter_pledge_pct}% (As of: ${formatAsOf(asOfMap.promoter_pledge_pct)} · ${asOfMap.promoter_pledge_pct?.source || 'feed'})`
                      : <UnavailableValue label={`Data unavailable — ${asOfMap.promoter_pledge_pct?.note || 'Unavailable'}`} />}
                  </li>
                  <li>
                    <strong className="text-white">ROCE %:</strong>{' '}
                    {fund.roce_pct !== null && fund.roce_pct !== undefined
                      ? `${fund.roce_pct}% (As of: ${formatAsOf(asOfMap.roce_pct)} · ${asOfMap.roce_pct?.source || 'dalalos'})`
                      : <UnavailableValue label={`Data unavailable — ${asOfMap.roce_pct?.note || 'Unavailable'}`} />}
                  </li>
                </ul>
              </div>
            </div>
          )
        )}

        {activeTab === 'watchlist' && (
          <WatchlistPanel
            activeTicker={data?.ticker}
            onSelectTicker={onSelectTicker}
            onCompareTickers={onCompareTickers}
            authKey={authKey}
          />
        )}

        {activeTab === 'compare' && (
          <ComparisonView initialTickers={compareList} onSelectTicker={onSelectTicker} />
        )}

        {activeTab === 'screener' && <ScreenerPanel onSelectTicker={onSelectTicker} />}

        {activeTab === 'portfolio' && (
          <PortfolioPanel onSelectTicker={onSelectTicker} authKey={authKey} />
        )}

        {activeTab === 'alerts' && (
          <AlertsPanel
            activeTicker={data?.ticker}
            currentScore={scores.overall}
            currentStop={data?.reference_levels?.stop_loss}
            authKey={authKey}
          />
        )}

        {activeTab === 'backtest' && (
          <BacktestPanel
            backtest={backtestState.backtest}
            statusLabel={backtestState.statusLabel}
            loading={backtestState.loading}
            error={backtestState.error}
            onRun={backtestState.execute}
          />
        )}

        {activeTab === 'methodology' && (
          methodologyLoading ? (
            <LoadingPanel message="Loading scoring methodology from backend..." />
          ) : methodology ? (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
              <div className="glass-card p-5">
                <h3 className="text-sm font-bold text-white mb-3">Scoring Weights &amp; Missing-Data Policy</h3>
                <ul className="space-y-2.5 text-xs text-slate-300 leading-relaxed">
                  <li>
                    <strong className="text-white">Nominal Pillar Weights:</strong> Technical{' '}
                    {Math.round(methodology.pillar_weights.technical * 100)}%, Fundamental{' '}
                    {Math.round(methodology.pillar_weights.fundamental * 100)}%, Sentiment{' '}
                    {Math.round(methodology.pillar_weights.sentiment * 100)}%, Risk/Reward{' '}
                    {Math.round(methodology.pillar_weights.risk_reward * 100)}%.
                  </li>
                  <li>
                    <strong className="text-white">Missing-Data Policy:</strong> {methodology.missing_data_policy}
                  </li>
                  <li>
                    <strong className="text-white">Disclaimer:</strong> {methodology.disclaimer}
                  </li>
                </ul>
              </div>
              <div className="glass-card p-5">
                <h3 className="text-sm font-bold text-white mb-3">Data Sources, Terms &amp; Known Gaps</h3>
                <ul className="space-y-2 text-xs text-slate-300 leading-relaxed">
                  <li>
                    <strong className="text-white">Implemented Indicators:</strong>{' '}
                    {(methodology.implemented_indicators || []).join('; ')}.
                  </li>
                  {(methodology.data_sources_and_terms || []).map((item, idx) => (
                    <li key={idx}>
                      <strong className="text-white">Source &amp; Terms:</strong> {item}
                    </li>
                  ))}
                </ul>
              </div>
            </div>
          ) : (
            <EmptyPanel title="Methodology unavailable" description="Could not fetch methodology from backend." />
          )
        )}
      </div>
    </section>
  );
}
