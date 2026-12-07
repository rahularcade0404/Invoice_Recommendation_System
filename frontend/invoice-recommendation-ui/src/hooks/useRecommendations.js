import { useCallback, useEffect, useState } from 'react';
import { getRecommendations } from '../api/recommendationApi';
import {
  sanitizeRecommendations,
  sanitizeStateRows,
  sanitizePartGroupRows,
} from '../utils/validators';

const IDLE = { status: 'idle', data: null, error: null, dropped: 0 };

/** Fetches all 4 datasets for a client. Cancels stale requests when the client changes quickly. */
export default function useRecommendations(client) {
  const [state, setState] = useState(IDLE);
  const [nonce, setNonce] = useState(0);
  const retry = useCallback(() => setNonce((n) => n + 1), []);

  useEffect(() => {
    if (!client) { setState(IDLE); return undefined; }
    const ctrl = new AbortController();
    setState((s) => ({ ...s, status: 'loading', error: null }));

    getRecommendations(client, ctrl.signal)
      .then((res) => {
        const c = sanitizeRecommendations(res.collaborative);
        const m = sanitizeRecommendations(res.majorityReorder);
        const s = sanitizeRecommendations(res.sameState);
        const t = sanitizeStateRows(res.stateTop);
        const g = sanitizePartGroupRows(res.statePartGroups);
        setState({
          status: 'success',
          error: null,
          dropped: c.dropped + m.dropped + s.dropped + t.dropped + g.dropped,
          data: {
            state: res.state,
            collaborative: c.valid,
            majorityReorder: m.valid,
            sameState: s.valid,
            sameStateContact: res.sameStateContact?.[0] ?? null,
            stateTop: t.valid,
            statePartGroups: g.valid,
          },
        });
      })
      .catch((e) => { if (e.name !== 'AbortError') setState({ ...IDLE, status: 'error', error: e }); });

    return () => ctrl.abort();
  }, [client, nonce]);

  return { ...state, retry };
}
