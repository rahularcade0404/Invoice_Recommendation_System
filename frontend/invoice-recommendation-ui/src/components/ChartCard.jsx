import React from 'react';

export default function ChartCard({ title, subtitle, accent, icon, views = [], view, onViewChange, hint, children, footer }) {
  return (
    <section className="card" style={{ '--accent': accent }}>
      <div className="card-head">
        <span className="card-icon">{icon}</span>
        <div className="card-titles">
          <h3>{title}</h3>
          <small>{subtitle}</small>
        </div>
        <div className="view-switch">
          {views.map((v) => (
            <button key={v.id} title={v.label} className={v.id === view ? 'active' : ''} onClick={() => onViewChange(v.id)}>
              {v.icon}
            </button>
          ))}
        </div>
      </div>
      {hint && <div className="card-hint">{hint}</div>}
      <div className="card-body">{children}</div>
      {footer && <div className="card-footer">{footer}</div>}
    </section>
  );
}
