import React, { useMemo, useState } from 'react';
import { PieChart as PieIcon, BarChart3, List } from 'lucide-react';
import ChartCard from './ChartCard';
import { PieChart, BarChart, RankedList } from './visuals';
import { sumBy } from '../utils/aggregate';

const VIEWS = [
  { id: 'pie', icon: <PieIcon size={16} />, label: 'Part group share (pie)' },
  { id: 'bar', icon: <BarChart3 size={16} />, label: 'Top items (bar)' },
  { id: 'list', icon: <List size={16} />, label: 'Recommendation list' },
];

/** Generic recommendation card: pie (part-group mix) + bar (top materials) + list. */
export default function RecommendationCard({
  title, subtitle, accent, icon, items, loading, detailMetrics = [], defaultView = 'pie',
}) {
  const [view, setView] = useState(defaultView);
  const byGroup = useMemo(() => sumBy(items, 'partGroup', 'value'), [items]);
  const topMaterials = useMemo(
    () => items.slice().sort((a, b) => b.value - a.value).slice(0, 8)
      .map((i) => ({ name: i.material, value: i.value })),
    [items]
  );
  const valueLabel = items[0]?.valueLabel ?? 'Value';

  let body;
  if (loading) body = <div className="state-msg">Loading…</div>;
  else if (!items.length) body = <div className="state-msg">No recommendations for this client.</div>;
  else if (view === 'pie') body = <PieChart data={byGroup} valueLabel={valueLabel} />;
  else if (view === 'bar') body = <BarChart data={topMaterials} valueLabel={valueLabel} />;
  else body = <RankedList rows={items} detailMetrics={detailMetrics} />;

  return (
    <ChartCard title={title} subtitle={subtitle} accent={accent} icon={icon}
      views={VIEWS} view={view} onViewChange={setView}
      hint={view === 'list' ? 'Recommendation item · backend metric' : view === 'pie' ? `${valueLabel} by part group` : `Top 8 items by ${valueLabel.toLowerCase()}`}
      footer={!loading && items.length > 0 && <div className="muted">{items.length} recommendation items</div>}>
      {body}
    </ChartCard>
  );
}
