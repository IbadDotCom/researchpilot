import { useEffect, useState } from 'react'
import { listEvals, listBaselines, runEval, EvalRun, Baseline } from '../api/eval'

function formatNumber(n: number) {
  return n.toFixed(3)
}

export default function EvalDashboard() {
  const [runs, setRuns] = useState<EvalRun[]>([])
  const [baselines, setBaselines] = useState<Record<string, Baseline>>({})
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    loadData()
  }, [])

  async function loadData() {
    try {
      const [r, b] = await Promise.all([listEvals(), listBaselines()])
      setRuns(r)
      setBaselines(b)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unknown error')
    }
  }

  async function handleRun(configName: string) {
    setLoading(true)
    setError(null)
    try {
      const metrics = await runEval(configName)
      await loadData()
      alert(`${configName} eval complete: Recall@5 = ${formatNumber(metrics.recall_at_5)}`)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Eval failed')
    } finally {
      setLoading(false)
    }
  }

  // Aggregate runs by config
  const latestByConfig: Record<string, EvalRun> = {}
  for (const run of runs) {
    const existing = latestByConfig[run.config_name]
    if (!existing || run.created_at > existing.created_at) {
      latestByConfig[run.config_name] = run
    }
  }

  const configs = ['dense', 'hybrid', 'rerank']

  return (
    <div className="p-6 max-w-4xl mx-auto">
      <h1 className="text-2xl font-bold mb-6">Evaluation Dashboard</h1>

      {error && (
        <div className="bg-red-50 border border-red-200 text-red-800 p-4 rounded mb-4">
          {error}
        </div>
      )}

      <div className="flex gap-2 mb-6">
        {configs.map(cfg => (
          <button
            key={cfg}
            onClick={() => handleRun(cfg)}
            disabled={loading}
            className={`px-4 py-2 rounded border ${loading ? 'opacity-50' : ''}`}
          >
            Run {cfg}
          </button>
        ))}
        {loading && <span className="text-sm text-gray-500 self-center">Running...</span>}
      </div>

      <div className="bg-white rounded-lg shadow border overflow-hidden">
        <h2 className="px-6 py-4 border-b font-semibold">Latest Results by Config</h2>
        <table className="w-full text-left">
          <thead>
            <tr>
              <th className="px-4 py-2">Config</th>
              <th className="px-4 py-2">Metric</th>
              <th className="px-4 py-2">Value</th>
              <th className="px-4 py-2">Run ID</th>
              <th className="px-4 py-2">Created</th>
            </tr>
          </thead>
          <tbody>
            {configs.map(cfg => {
              const run = latestByConfig[cfg]
              if (!run) {
                return (
                  <tr key={cfg}>
                    <td className="px-4 py-2">{cfg}</td>
                    <td colSpan="4" className="px-4 py-2 text-gray-400 italic">
                      No data
                    </td>
                  </tr>
                )
              }
              return (
                <tr key={cfg}>
                  <td className="px-4 py-2">{run.config_name}</td>
                  <td className="px-4 py-2">{run.metric_name}</td>
                  <td className="px-4 py-2 font-mono">{formatNumber(run.metric_value)}</td>
                  <td className="px-4 py-2 text-xs text-gray-500 truncate">
                    {run.run_id.slice(0, 8)}...
                  </td>
                  <td className="px-4 py-2 text-xs text-gray-500">
                    {new Date(run.created_at).toLocaleString()}
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>

      <div className="mt-6 bg-white rounded-lg shadow border p-6">
        <h2 className="font-semibold mb-4">Ablation Summary</h2>
        <p className="text-sm text-gray-600 mb-4">
          Compare retrieval configs. Higher is better for all metrics.
        </p>
        <table className="w-full text-left border-collapse">
          <thead>
            <tr>
              <th className="px-4 py-2 border-b">Metric</th>
              {configs.map(cfg => (
                <th key={cfg} className="px-4 py-2 border-b text-center">
                  {cfg}
                </th>
              ))}
            </tr>
          </thead>
            <tbody>
            {['recall_at_5', 'mrr_at_5', 'ndcg_at_5'].map(metric => {
              const label = metric.replace('_', ' ').toUpperCase()
              return (
                <tr key={metric}>
                  <td className="px-4 py-2 border-b font-medium">{label}</td>
                  {configs.map(cfg => {
                    const run = latestByConfig[cfg]
                    const value = run && run.metric_name === metric ? run.metric_value : null
                    return (
                      <td key={cfg} className="px-4 py-2 border-b text-center font-mono">
                        {value !== null ? formatNumber(value) : '—'}
                      </td>
                    )
                  })}
                </tr>
              )
            })}
            </tbody>
          </table>
        </div>

      <div className="mt-6 bg-white rounded-lg shadow border p-6">
        <h2 className="font-semibold mb-4">Saved Baselines</h2>
        {Object.keys(baselines).length === 0 ? (
          <p className="text-gray-500 italic">No baselines saved yet.</p>
        ) : (
          <table className="w-full text-left">
            <thead>
              <tr>
                <th className="px-4 py-2 border-b">Config</th>
                <th className="px-4 py-2 border-b">Recall@5</th>
                <th className="px-4 py-2 border-b">MRR@5</th>
                <th className="px-4 py-2 border-b">nDCG@5</th>
                <th className="px-4 py-2 border-b">Created</th>
              </tr>
            </thead>
            <tbody>
              {Object.entries(baselines).map(([cfg, b]) => (
                <tr key={cfg}>
                  <td className="px-4 py-2 border-b">{b.config}</td>
                  <td className="px-4 py-2 border-b font-mono">{formatNumber(b.metrics.recall_at_5)}</td>
                  <td className="px-4 py-2 border-b font-mono">{formatNumber(b.metrics.mrr_at_5)}</td>
                  <td className="px-4 py-2 border-b font-mono">{formatNumber(b.metrics.ndcg_at_5)}</td>
                  <td className="px-4 py-2 border-b text-xs text-gray-500">
                    {new Date(b.created_at).toLocaleString()}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  )
}
