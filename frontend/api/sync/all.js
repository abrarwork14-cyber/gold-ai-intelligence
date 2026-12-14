import { buildSimpleDashboardPayload, clearCaches } from '../_lib/intelligence.js';

export default async function handler(req, res) {
  try {
    clearCaches();
    await buildSimpleDashboardPayload(null, true);
    res.status(200).json({ status: 'ok', refreshed: true, timestamp: new Date().toISOString() });
  } catch (err) {
    res.status(500).json({ detail: err?.message || 'Sync failed' });
  }
}
