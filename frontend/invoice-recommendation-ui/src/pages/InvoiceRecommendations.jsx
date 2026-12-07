import React, { useState } from 'react';
import { Users, Repeat2, MapPin } from 'lucide-react';
import useClients from '../hooks/useClients';
import useRecommendations from '../hooks/useRecommendations';
import { validateClient } from '../utils/validators';
import ClientSelector from '../components/ClientSelector';
import RecommendationCard from '../components/RecommendationCard';
import StateTopMaterialsCard from '../components/StateTopMaterialsCard';
import StatePartGroupsCard from '../components/StatePartGroups';
import ErrorBoundary from '../components/ErrorBoundary';
import { pct, qty } from '../utils/format';

const majorityDetailMetrics = [
  { field: 'previouslyBoughtQuantity', label: 'Previously bought qty', format: qty },
  { field: 'recommendationScore', label: 'Recommendation score', format: pct },
];
const sameStateDetailMetrics = [
  { field: 'recommendationScore', label: 'Recommendation score', format: pct },
];

export default function InvoiceRecommendations() {
  const { names, loading: clientsLoading, error: clientsError, retry: retryClients } = useClients();
  const [client, setClient] = useState(null);

  // only fetch when the selection passes validation
  const validClient = client && validateClient(client, names) === null ? client : null;
  const { status, data, error, dropped, retry } = useRecommendations(validClient);
  const loading = status === 'loading';
  const clientDetails = status === 'success' ? data?.sameStateContact : null;
  const purchasedPartGroups = clientDetails?.Purchased_Part_Groups
    ? clientDetails.Purchased_Part_Groups.split(',').map((group) => group.trim()).filter(Boolean)
    : [];

  return (
    <div className="report">
      {/* ROW 1 */}
      <ClientSelector names={names} value={client} onChange={setClient} loading={clientsLoading} />

      {clientDetails && (
        <section className="client-details" aria-label="Selected client details">
          <div className="client-detail-card">
            <span className="client-detail-label">Contact ID (MD)</span>
            <strong>{clientDetails.Contact_ID || 'Not available'}</strong>
          </div>
          {purchasedPartGroups.length > 0
            ? purchasedPartGroups.map((group, index) => (
              <div className="client-detail-card" key={`${group}-${index}`}>
                <span className="client-detail-label">Purchased Part Group</span>
                <strong>{group}</strong>
              </div>
            ))
            : (
              <div className="client-detail-card">
                <span className="client-detail-label">Purchased Part Groups</span>
                <strong>None recorded</strong>
              </div>
            )}
          <div className="client-detail-card">
            <span className="client-detail-label">State</span>
            <strong>{clientDetails.State || 'Not available'}</strong>
          </div>
        </section>
      )}

      {clientsError && (
        <div className="state-msg err">
          Could not load clients: {clientsError.message}{' '}
          <button className="link-btn" onClick={retryClients}>Retry</button>
        </div>
      )}
      {status === 'error' && (
        <div className="state-msg err">
          Could not load recommendations: {error?.message} <button className="link-btn" onClick={retry}>Retry</button>
        </div>
      )}
      {dropped > 0 && <div className="warn">{dropped} invalid record(s) were ignored.</div>}

      {!validClient && !clientsError && status !== 'error' && (
        <div className="state-msg">Select a client to view invoice recommendations.</div>
      )}

      <ErrorBoundary>
        {/* ROW 2 */}
        <div className="reco-grid">
          <RecommendationCard title="Collaborative Recommendations" subtitle="Bought by similar clients"
            accent="#ccd820c9" icon={<Users size={18} />} items={data?.collaborative ?? []} loading={loading} />
          <RecommendationCard title="Majority Reorders Recommendations" subtitle="Frequently reordered materials"
            accent="#e8710f" icon={<Repeat2 size={18} />} items={data?.majorityReorder ?? []} loading={loading}
            detailMetrics={majorityDetailMetrics} />
          <RecommendationCard title="Same State Recommendations" subtitle="Popular within the client's state"
            accent="#2f80ed" icon={<MapPin size={18} />} items={data?.sameState ?? []} loading={loading}
            detailMetrics={sameStateDetailMetrics} />
        </div>

        {/* ROW 3 */}
        <StateTopMaterialsCard rows={data?.stateTop ?? []} state={data?.state} loading={loading} />
        <StatePartGroupsCard rows={data?.statePartGroups ?? []} state={data?.state} loading={loading} />
      </ErrorBoundary>
    </div>
  );
}
