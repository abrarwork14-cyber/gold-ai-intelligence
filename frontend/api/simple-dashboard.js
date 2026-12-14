import { buildSimpleDashboardPayload } from './_lib/intelligence.js';

export default async function handler(req, res) {
  try {
    const eventIdRaw = req.query?.event_id;
    const eventId = eventIdRaw ? Number(eventIdRaw) : null;
    const data = await buildSimpleDashboardPayload(eventId, false);
    res.setHeader('Cache-Control', 's-maxage=30, stale-while-revalidate=30');
    res.status(200).json(data);
  } catch (err) {
    res.status(500).json({ detail: err?.message || 'Failed to load dashboard' });
  }
}
