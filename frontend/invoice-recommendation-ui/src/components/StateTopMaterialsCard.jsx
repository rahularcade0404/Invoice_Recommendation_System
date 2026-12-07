import React from 'react';
import DataGrid, { Column, Paging, Summary, TotalItem } from 'devextreme-react/data-grid';
import { MapPinned } from 'lucide-react';
import { qty, pct } from '../utils/format';

/** Row 3: top 10 materials purchased in the client's state. */
export default function StateTopMaterialsCard({ rows, state, loading }) {
  return (
    <section className="card" style={{ '--accent': '#128c7e' }}>
      <div className="card-head">
        <span className="card-icon"><MapPinned size={18} /></span>
        <div className="card-titles">
          <h3>TOP 10 STATE MATERIALS{state ? ` — ${state.toUpperCase()}` : ''}</h3>
          <small>Leading materials by invoice quantity in this state</small>
        </div>
      </div>

      <div className="card-body" style={{ marginTop: 12 }}>
        <DataGrid dataSource={rows} keyExpr="material" showBorders rowAlternationEnabled columnAutoWidth
          noDataText={loading ? 'Loading…' : 'Select a client to see state-level leaders'}>
          <Paging enabled={false} />
          <Column caption="#" width={50} alignment="center"
            cellRender={(c) => c.rowIndex + 1} allowSorting={false} />
          <Column dataField="state" caption="State" />
          <Column dataField="material" caption="Material" />
          <Column dataField="materialDesc" caption="Material DESC" />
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
            <TotalItem column="totalQty" summaryType="sum" displayFormat="Total: {0}" customizeText={(c) => `Total: ${qty(c.value)}`} />
            <TotalItem column="sharePct" summaryType="sum" customizeText={(c) => `Top 10: ${pct(c.value)}`} />
          </Summary>
        </DataGrid>
      </div>
    </section>
  );
}
