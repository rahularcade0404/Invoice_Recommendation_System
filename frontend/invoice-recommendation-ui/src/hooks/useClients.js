import { useCallback, useEffect, useMemo, useState } from 'react';
import { getClients } from '../api/recommendationApi';
import { isNonEmptyString } from '../utils/validators';

/** Loads the client list and guarantees unique, trimmed, alphabetically sorted names. */
export default function useClients() {
  const [raw, setRaw] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [nonce, setNonce] = useState(0);
  const retry = useCallback(() => setNonce((n) => n + 1), []);

  useEffect(() => {
    const ctrl = new AbortController();
    setLoading(true);
    setError(null);
    getClients(ctrl.signal)
      .then(setRaw)
      .catch((e) => e.name !== 'AbortError' && setError(e))
      .finally(() => !ctrl.signal.aborted && setLoading(false));
    return () => ctrl.abort();
  }, [nonce]);

  const clients = useMemo(() => {
    const m = new Map();
    raw.forEach((c) => { if (c && isNonEmptyString(c.name)) m.set(c.name.trim(), { ...c, name: c.name.trim() }); });
    return [...m.values()].sort((a, b) => a.name.localeCompare(b.name));
  }, [raw]);

  const names = useMemo(() => clients.map((c) => c.name), [clients]);
  return { clients, names, loading, error, retry };
}
