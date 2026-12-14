export default function handler(req, res) {
  res.status(200).json({
    status: 'ok',
    timestamp: new Date().toISOString(),
    independent_mode: true,
    runtime: 'vercel-serverless',
  });
}
