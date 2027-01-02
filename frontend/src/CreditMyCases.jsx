import React, {useCallback, useEffect, useState} from 'react';
import {formatIndianAmount} from './formatters';
import {onlyAssignedCreditCases} from './creditAccess.js';

export default function CreditMyCases({request, branch, branches}) {
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const branchKey=(branches||[branch]).join(',');
  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const results = await Promise.all(branchKey.split(",").filter(Boolean).map(id=>request(`/los/credit/queue?branch_id=${id}`)));
      setItems(onlyAssignedCreditCases(results.flatMap(result=>result?.items||[])));
    } catch {
      setItems([]);
      setError('Your assigned Credit cases could not be loaded. Retry.');
    } finally {
      setLoading(false);
    }
  }, [request, branchKey]);

  useEffect(() => { load(); }, [load]);

  return <section className="dashboard-wide-widget my-credit-cases" aria-label="My Credit cases">
    <div className="register-head"><h2>My Credit cases</h2><span>{loading||error?'—':`${items.length} assigned`}</span></div>
    {error ? <div className="error-banner" role="alert">{error} <button type="button" className="secondary" disabled={loading} onClick={load}>{loading ? 'Retrying…' : 'Retry'}</button></div>
      : loading ? <p>Loading your assigned cases…</p>
        : items.length ? <div className="my-credit-case-list">{items.map(item => <a key={item.id}
          href={`?branch=${item.branch_id||branch}&case=${encodeURIComponent(item.application_number)}`}>
          <strong>{item.application_number}</strong>
          <span>{item.product_code} · {formatIndianAmount(item.requested_amount)}</span>
          <small>{item.sub_stage} · Assigned to {item.assigned_analyst_name || 'you'}</small>
        </a>)}</div>
          : <p className="empty">No Credit cases are assigned to you.</p>}
  </section>;
}
