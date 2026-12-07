import React from 'react';
import { Chart, Series, Legend, Tooltip, ValueAxis, ArgumentAxis, Label } from 'devextreme-react/chart';
import { PieChart as DxPieChart, Series as PieSeries, Legend as PieLegend, Tooltip as PieTooltip } from 'devextreme-react/pie-chart';
import { PALETTE, qty, compact, pct } from '../utils/format';

export function PieChart({ data, valueLabel = 'Value', height = 280 }) {
  return (
    <DxPieChart dataSource={data} height={height} palette={PALETTE}>
      <PieSeries argumentField="name" valueField="value" />
      <PieLegend verticalAlignment="bottom" horizontalAlignment="center" itemTextPosition="right"
      customizeText={(i) => `${i.pointName}  ${pct(data[i.pointIndex]?.pct)}`} />
      <PieTooltip enabled customizeTooltip={(t) => ({ text: `${t.argumentText}: ${qty(t.value)} ${valueLabel}` })} />
    </DxPieChart>
  );
}

export function BarChart({ data, valueLabel = 'Value', rotated = true, height = 300 }) {
  return (
    <Chart dataSource={data} rotated={rotated} height={height}
      customizePoint={(p) => ({ color: PALETTE[p.index % PALETTE.length] })}>
      <Series type="bar" argumentField="name" valueField="value" />
      <ArgumentAxis><Label overlappingBehavior="rotate" /></ArgumentAxis>
      <ValueAxis><Label customizeText={(v) => compact(v.value)} /></ValueAxis>
      <Legend visible={false} />
      <Tooltip enabled customizeTooltip={(t) => ({ text: `${t.argumentText}: ${qty(t.value)} ${valueLabel}` })} />
    </Chart>
  );
}

export function RankedList({ rows, detailMetrics = [] }) {
  return (
    <ul className="ranked">
      {rows.map((r) => (
        <li key={r.material} className={detailMetrics.length ? 'has-details' : ''}>
          <span className="rk-name" title={r.material}>{r.material}<em>{r.partGroup}</em></span>
          <span className="rk-val">
            <span className="rk-metric">
              <em>{r.valueLabel}</em>
              <strong>{r.valueFormat === 'percent' ? pct(r.value) : qty(r.value)}</strong>
            </span>
            {detailMetrics.map(({ field, label, format }) => (
              Number.isFinite(r[field]) && (
                <span className="rk-extra" key={field}>
                  <em>{label}</em><strong>{format(r[field])}</strong>
                </span>
              )
            ))}
          </span>
        </li>
      ))}
    </ul>
  );
}
