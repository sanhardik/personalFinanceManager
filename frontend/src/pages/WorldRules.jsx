import { useState, useEffect, useCallback } from 'react';
import { Globe, RefreshCw, Info, AlertTriangle, ChevronDown, ChevronRight } from 'lucide-react';
import { fetchWorldDefinitions, fetchWorldPortfolio, refreshMacro } from '../api/worldRules';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { cn } from '@/lib/utils';

const pct = (v) => (v == null ? '—' : `${(v * 100).toFixed(0)}%`);

// Heat colour for a flagged revenue share (0..1).
const heat = (v) => {
  if (!v) return 'bg-slate-50 text-slate-300';
  if (v < 0.25) return 'bg-amber-100 text-amber-800';
  if (v < 0.6) return 'bg-orange-200 text-orange-900';
  return 'bg-red-300 text-red-950';
};

function HelpBlock({ title, text }) {
  if (!text) return null;
  return (
    <div className="mb-2">
      <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-400">{title}</p>
      <p className="text-sm text-slate-600">{text}</p>
    </div>
  );
}

function RuleCard({ rule, data, evidence }) {
  const [open, setOpen] = useState(false);
  const flagged = data?.flagged_share ?? 0;
  const unscored = data?.unscored_share ?? 0;
  return (
    <Card>
      <CardHeader className="pb-2">
        <div className="flex items-start justify-between gap-2">
          <CardTitle className="text-sm font-semibold text-slate-800">
            {rule.chapter ? `${rule.chapter}. ` : ''}{rule.name}
          </CardTitle>
          <Badge variant="outline" className="text-[10px] shrink-0">{evidence ?? '—'}</Badge>
        </div>
      </CardHeader>
      <CardContent className="space-y-3">
        <div>
          <div className="flex justify-between text-xs text-slate-500 mb-1">
            <span>Revenue in flagged countries</span>
            <span className="font-medium text-slate-800">{pct(flagged)}</span>
          </div>
          <div className="h-2 rounded bg-slate-100 overflow-hidden flex">
            <div className="bg-red-400" style={{ width: `${flagged * 100}%` }} />
            <div className="bg-slate-300" style={{ width: `${unscored * 100}%` }} />
          </div>
          <p className="text-[11px] text-slate-400 mt-1">{pct(unscored)} unscored (regions / no data)</p>
        </div>

        {data?.top_holdings?.length > 0 && (
          <p className="text-xs text-slate-500">
            Most exposed:{' '}
            {data.top_holdings.map((h) => `${h.security_code} ${pct(h.flagged_share)}`).join(', ')}
          </p>
        )}

        <button
          onClick={() => setOpen(!open)}
          className="flex items-center gap-1 text-xs text-blue-600 hover:text-blue-800"
        >
          <Info className="h-3 w-3" /> {open ? 'Hide help' : 'What does this mean?'}
        </button>
        {open && (
          <div className="border-t border-slate-100 pt-2">
            <HelpBlock title="Summary" text={rule.help?.summary} />
            <HelpBlock title="How it is scored" text={rule.help?.how_scored} />
            <HelpBlock title="Impact on a stock" text={rule.help?.stock_impact} />
            <HelpBlock title="What to watch" text={rule.help?.watch} />
          </div>
        )}
      </CardContent>
    </Card>
  );
}

function HoldingsTable({ holdings, rules }) {
  const [expanded, setExpanded] = useState(null);
  const sorted = [...holdings].sort(
    (a, b) => b.rules_flagged - a.rules_flagged || a.security_code.localeCompare(b.security_code)
  );
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="text-left text-xs text-slate-500 border-b border-slate-200">
            <th className="py-2 pr-2 w-6" />
            <th className="py-2 pr-3">Security</th>
            <th className="py-2 pr-3 text-center">Rules flagged</th>
            {rules.map((r) => (
              <th key={r.id} className="py-2 px-1 text-center font-normal" title={r.name}>
                {r.chapter ?? r.id.slice(0, 3)}
              </th>
            ))}
            <th className="py-2 pl-3">SWS</th>
          </tr>
        </thead>
        <tbody>
          {sorted.map((h) => {
            const isOpen = expanded === h.security_code;
            return (
              <>
                <tr key={h.security_code} className="border-b border-slate-100 hover:bg-slate-50 cursor-pointer"
                    onClick={() => setExpanded(isOpen ? null : h.security_code)}>
                  <td className="py-1.5 pr-2 text-slate-400">
                    {isOpen ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
                  </td>
                  <td className="py-1.5 pr-3 font-medium text-slate-800">
                    {h.security_code}
                    {h.needs_review && (
                      <Badge variant="outline" className="ml-2 text-[10px] text-amber-700 border-amber-300">review</Badge>
                    )}
                  </td>
                  <td className="py-1.5 pr-3 text-center">{h.rules_flagged}/{rules.length}</td>
                  {rules.map((r) => {
                    const v = h.rules[r.id]?.flagged_share ?? 0;
                    return (
                      <td key={r.id} className="px-0.5 py-1">
                        <div className={cn('rounded text-center text-[11px] py-1', heat(v))}>
                          {v ? pct(v) : '·'}
                        </div>
                      </td>
                    );
                  })}
                  <td className="py-1.5 pl-3 text-slate-500 whitespace-nowrap">
                    {h.sws?.valuation_score != null ? `${h.sws.valuation_score}/6` : '—'}
                  </td>
                </tr>
                {isOpen && (
                  <tr key={`${h.security_code}-d`} className="bg-slate-50">
                    <td />
                    <td colSpan={rules.length + 3} className="py-2 text-xs text-slate-600">
                      {rules.map((r) => {
                        const c = h.rules[r.id]?.contributors ?? [];
                        if (!c.length) return null;
                        return (
                          <p key={r.id}>
                            <span className="font-medium">{r.name}:</span>{' '}
                            {c.map((x) => `${x.country_code} ${pct(x.weight)} (${x.status})`).join(', ')}
                          </p>
                        );
                      })}
                      {h.rules_flagged === 0 && <p>No flagged exposure from available data.</p>}
                    </td>
                  </tr>
                )}
              </>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export default function WorldRules() {
  const [defs, setDefs] = useState(null);
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [refreshMsg, setRefreshMsg] = useState(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [d, p] = await Promise.all([fetchWorldDefinitions(), fetchWorldPortfolio()]);
      setDefs(d);
      setData(p);
    } catch (e) {
      setError(e.response?.data?.detail || e.message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const onRefresh = async () => {
    setRefreshing(true);
    setRefreshMsg(null);
    try {
      const r = await refreshMacro();
      setRefreshMsg(
        `Updated ${r.indicators_saved} data points for ${r.countries.length} countries` +
        (r.errors.length ? ` (${r.errors.length} indicator errors)` : '')
      );
      await load();
    } catch (e) {
      setRefreshMsg(`Refresh failed: ${e.response?.data?.detail || e.message}`);
    } finally {
      setRefreshing(false);
    }
  };

  if (loading && !data) return <p className="text-slate-500">Loading…</p>;
  if (error) return <p className="text-red-600">Could not load World Rules: {error}</p>;
  if (!defs || !data) return null;

  const { summary, holdings } = data;
  const rules = defs.rules;
  const noData = holdings.length === 0;

  return (
    <div className="space-y-6">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h2 className="text-xl font-semibold text-slate-800 flex items-center gap-2">
            <Globe className="h-5 w-5 text-blue-600" /> World Rules
          </h2>
          <p className="text-sm text-slate-500 mt-1">
            Where your holdings earn revenue, tested against Ruchir Sharma's 10 Rules of Successful Nations.
          </p>
        </div>
        <div className="text-right">
          <Button onClick={onRefresh} disabled={refreshing} variant="outline" size="sm">
            <RefreshCw className={cn('h-4 w-4 mr-1', refreshing && 'animate-spin')} />
            {refreshing ? 'Fetching…' : 'Refresh macro data'}
          </Button>
          {refreshMsg && <p className="text-xs text-slate-500 mt-1">{refreshMsg}</p>}
        </div>
      </div>

      <div className="flex gap-2 rounded border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900">
        <AlertTriangle className="h-4 w-4 mt-0.5 shrink-0" />
        <p>
          These are signals from the book's tests, not financial advice. {defs.help?.aggregate}
        </p>
      </div>

      {noData ? (
        <Card><CardContent className="py-8 text-center text-sm text-slate-500">
          No holdings have country exposure loaded yet. Load it via <code>PUT /api/world-rules/exposure</code>,
          then press “Refresh macro data”.
        </CardContent></Card>
      ) : (
        <>
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
            <Card><CardContent className="pt-4">
              <p className="text-xs text-slate-500">Rules with flagged exposure</p>
              <p className="text-2xl font-semibold text-slate-800">{summary.rules_flagged}/{rules.length}</p>
            </CardContent></Card>
            <Card><CardContent className="pt-4">
              <p className="text-xs text-slate-500">Holdings</p>
              <p className="text-2xl font-semibold text-slate-800">{summary.holdings}</p>
            </CardContent></Card>
            <Card><CardContent className="pt-4">
              <p className="text-xs text-slate-500">Weighting</p>
              <p className="text-2xl font-semibold text-slate-800 capitalize">{summary.weighting}</p>
            </CardContent></Card>
            <Card><CardContent className="pt-4">
              <p className="text-xs text-slate-500">Exposure needing review</p>
              <p className="text-2xl font-semibold text-slate-800">{summary.needs_review.length}</p>
            </CardContent></Card>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
            {rules.map((r) => (
              <RuleCard key={r.id} rule={r} data={summary.rules[r.id]} evidence={defs.evidence_by_rule?.[r.id]} />
            ))}
          </div>

          <Card>
            <CardHeader><CardTitle className="text-base">Holdings by rule</CardTitle></CardHeader>
            <CardContent>
              <p className="text-xs text-slate-400 mb-3">
                Each cell is the share of that holding's revenue in countries flagged warning or fail.
                Columns are the book's chapters. Click a row for the countries behind it.
              </p>
              <HoldingsTable holdings={holdings} rules={rules} />
            </CardContent>
          </Card>
        </>
      )}

      <Card>
        <CardHeader><CardTitle className="text-base">How to read this</CardTitle></CardHeader>
        <CardContent className="space-y-2 text-sm text-slate-600">
          {defs.help?.result_levels && <p>{defs.help.result_levels}</p>}
          {defs.help?.flags && <p>{defs.help.flags}</p>}
          {defs.caveats?.length > 0 && (
            <ul className="list-disc pl-5 text-slate-500">
              {defs.caveats.map((c, i) => <li key={i}>{c}</li>)}
            </ul>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
