import { buildLivePulsePayload } from './_lib/intelligence.js';

export default async function handler(req, res) {
  try {
    const data = await buildLivePulsePayload();
    res.setHeader('Cache-Control', 's-maxage=10, stale-while-revalidate=10');
    res.status(200).json(data);
  } catch (err) {
    res.status(500).json({ detail: err?.message || 'Live pulse failed' });
  }
}
