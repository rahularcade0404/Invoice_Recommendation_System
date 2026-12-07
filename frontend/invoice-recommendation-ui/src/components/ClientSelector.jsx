import React, { useMemo } from 'react';
import SelectBox from 'devextreme-react/select-box';
import Validator, { RequiredRule, CustomRule } from 'devextreme-react/validator';
import { ChevronUp, ChevronDown, UserSearch } from 'lucide-react';
import { validateClient } from '../utils/validators';

/**
 * Row 1: searchable dropdown of all unique contact names + spinner (prev/next) buttons.
 */
export default function ClientSelector({ names, value, onChange, loading }) {
  const index = useMemo(() => names.indexOf(value), [names, value]);
  const step = (d) => {
    if (!names.length) return;
    const next = index < 0 ? (d > 0 ? 0 : names.length - 1) : (index + d + names.length) % names.length; // wraps around
    onChange(names[next]);
  };

  return (
    <section className="card selector-card" style={{ '--accent': '#b5002a' }}>
      <span className="card-icon"><UserSearch size={18} /></span>
      <label className="selector-label" htmlFor="client-select">Client (Contact Name)</label>

      <div className="selector-control">
        <SelectBox
          inputAttr={{ id: 'client-select' }}
          dataSource={names}
          value={value}
          onValueChanged={(e) => onChange(e.value)}
          searchEnabled
          searchMode="contains"
          showClearButton
          placeholder={loading ? 'Loading clients…' : `Select a client (${names.length} available)`}
          disabled={loading || !names.length}
          dropDownOptions={{ height: 360 }}
          validationMessageMode="always"
        >
          <Validator>
            <RequiredRule message="Please select a client." />
            <CustomRule message="Selected client is not in the client list."
              validationCallback={(e) => validateClient(e.value, names) === null} />
          </Validator>
        </SelectBox>

        {/* spinner: step one client at a time */}
        <div className="spinner">
          <button type="button" aria-label="Previous client" disabled={loading || !names.length} onClick={() => step(-1)}><ChevronUp size={16} /></button>
          <button type="button" aria-label="Next client" disabled={loading || !names.length} onClick={() => step(1)}><ChevronDown size={16} /></button>
        </div>
      </div>

      <div className="selector-meta">
        {index >= 0 && <span>{index + 1} / {names.length}</span>}
      </div>
    </section>
  );
}
