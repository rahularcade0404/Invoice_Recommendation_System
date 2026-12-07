const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/+$/, '');

async function getJson(path, signal) {
  const response = await fetch(`${API_BASE_URL}${path}`, { signal });
  if (!response.ok) {
    let detail = `Request failed with status ${response.status}`;
    try {
      const body = await response.json();
      if (body.detail) {
        detail = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail);
      }
    } catch {
      // Keep the HTTP status message when the server does not return JSON.
    }
    throw new Error(detail);
  }
  return response.json();
}

/** Returns the unique backend clients as [{ name, state }]. */
export function getClients(signal) {
  return getJson('/api/invoice-reco/clients', signal);
}

/** Returns recommendation data for a selected client. */
export function getRecommendations(clientName, signal) {
  const client = encodeURIComponent(clientName);
  return getJson(`/api/invoice-reco/recommendations?client=${client}`, signal);
}
