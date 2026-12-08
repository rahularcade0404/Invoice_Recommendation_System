import React, { useMemo, useState } from 'react';
import { PieChart as PieIcon, BarChart3, List, Layers } from 'lucide-react';
import {
PieChart, Series as PieSeries, Legend as PieLegend, Tooltip as PieTooltip,
Label as PieLabel, Connector,
} from 'devextreme-react/pie-chart';
import { Chart, Series, Legend, Tooltip, ValueAxis, ArgumentAxis, Label, Title } from 'devextreme-react/chart';
import DataGrid, { Column, Paging, Summary, TotalItem } from 'devextreme-react/data-grid';
import { PALETTE, qty, compact, pct } from '../utils/format';

const TABS = [
{ id: 'pie', label: 'Part Group Proportion', icon: <PieIcon size={15} /> },
{ id: 'bar', label: 'Quantity Comparison', icon: <BarChart3 size={15} /> },
{ id: 'list', label: 'Leading Part Groups', icon: <List size={15} /> },
];

/**
 * Full-width card: top 7 leading part groups in the client's state.
 * rows = [{ state, partGroup, totalQty, sharePct }]  (already sanitized, sorted desc, max 7)
 */
export default function StatePartGroupsCard({ rows, state, loading }) {
const [tab, setTab] = useState('pie');
const totalQty = useMemo(() => rows.reduce((s, r) => s + r.totalQty, 0), [rows]);

let body;
if(loading) body = <div className="state-msg">Loading…</div>;
else if (!rows.length) body = <div className="state-msg">No part group data for this state.</div>;
else if (tab === 'pie') body = <PartGroupPie rows={rows} />;else if (tab === 'bar') body = <PartGroupBar rows={rows} />;
else body = <PartGroupTable rows={rows} />;

return (
    <section className="card" style={{ '--accent': '#128c7e' }}>
    <div className="card-head">
        <span className="card-icon"><Layers size={18} /></span>
        <div className="card-titles">
        <h3>TOP 7 STATE PART GROUPS{state ? ` — ${state.toUpperCase()}` : ''}</h3>
    <small>Leading part groups by invoice quantity in this state</small>
        </div>

        <div className="view-switch" role="tablist" aria-label="State part group views">
        {TABS.map((t) => (
          <button key={t.id} type="button" role="tab" aria-label={t.label}
            aria-selected={tab === t.id} title={t.label}
            className={tab === t.id ? 'active' : ''} onClick={() => setTab(t.id)}>
            {t.icon}
          </button>
        ))}
        </div>
    </div>

    <div className="card-body" style={{ marginTop: 18 }}>{body}</div>

    {!loading && rows.length > 0 && tab !== 'list' && (
        <div className="card-footer"><div className="muted">
        {rows.length} part groups · Total quantity sold: {qty(totalQty)}
        </div></div>
    )}
    </section>
);
}

/* Tab 1: proportion of part groups */
function PartGroupPie({ rows }) {
return (
    <PieChart dataSource={rows} palette={PALETTE} height={400} resolveLabelOverlapping="shift">
    <PieSeries argumentField="partGroup" valueField="totalQty">
        <PieLabel visible position="outside"
          customizeText={(a) => `${a.argumentText}: ${(a.percent * 100).toFixed(1)}%`}>
        <Connector visible width={1} />
        </PieLabel>
    </PieSeries>
    <PieLegend verticalAlignment="bottom" horizontalAlignment="center" itemTextPosition="right" />
      <PieTooltip enabled customizeTooltip={(t) => ({ text: `${t.argumentText}: ${qty(t.value)} (${(t.percent * 100).toFixed(1)}%)` })} />
    </PieChart>
);
}

/* Tab 2: x = part groups, y = quantity sold */
function PartGroupBar({ rows }) {
return (
    <Chart dataSource={rows} height={400}
    customizePoint={(p) => ({ color: PALETTE[p.index % PALETTE.length] })}>
    <Series type="bar" argumentField="partGroup" valueField="totalQty">
        <Label visible customizeText={(p) => compact(p.value)} />
    </Series>
    <ArgumentAxis><Title text="Part Group" /><Label overlappingBehavior="rotate" /></ArgumentAxis>
    <ValueAxis><Title text="Quantity Sold" /><Label customizeText={(v) => compact(v.value)} /></ValueAxis>
    <Legend visible={false} />
    <Tooltip enabled customizeTooltip={(t) => ({ text: `${t.argumentText}: ${qty(t.value)} units` })} />
    </Chart>
);
}

/* Tab 3: tabular view of the leading part groups */
function PartGroupTable({ rows }) {
return (
    <DataGrid dataSource={rows} keyExpr="partGroup" showBorders rowAlternationEnabled columnAutoWidth
      noDataText="No part group data for this state.">
      <Paging enabled={false} />
      <Column caption="#" width={50} alignment="center"
        cellRender={(c) => c.rowIndex + 1} allowSorting={false} />
      <Column dataField="partGroup" caption="Part Group" />
      <Column dataField="totalQty" caption="Total Quantity" dataType="number" sortOrder="desc" sortIndex={0}
        customizeText={(c) => qty(c.value)} />
      <Column dataField="sharePct" caption="State Market Share (%)" dataType="number" width={220}
        cellRender={({ value }) => (
          <div className="share-cell">
            <div className="share-bar"><i style={{ width: `${Math.min(100, value * 4)}%` }} /></div>
            <span>{pct(value)}</span>
          </div>
        )} />
      <Summary>
        <TotalItem column="totalQty" summaryType="sum" displayFormat="Total: {0}"
          customizeText={(c) => `Total: ${qty(c.value)}`} />
        <TotalItem column="sharePct" summaryType="sum"
          customizeText={(c) => `Top 7: ${pct(c.value)}`} />
      </Summary>
    </DataGrid>
);
}
