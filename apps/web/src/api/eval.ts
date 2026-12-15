const API_BASE = '/api'

export interface EvalRun {
  run_id: string
  config_name: string
  metric_name: string
  metric_value: number
  notes: string | null
  created_at: string
}

export interface EvalMetrics {
  recall_at_5: number
  mrr_at_5: number
  ndcg_at_5: number
}

export interface Baseline {
  config: string
  metrics: EvalMetrics
  created_at: string
}

export async function runEval(configName: string): Promise<EvalMetrics> {
  const res = await fetch(`${API_BASE}/evals/run?config_name=${configName}`, {
    method: 'POST',
  })
  if (!res.ok) throw new Error(`Eval run failed: ${res.status}`)
  const data = await res.json()
  return data.metrics
}

export async function listEvals(): Promise<EvalRun[]> {
  const res = await fetch(`${API_BASE}/evals/list`)
  if (!res.ok) throw new Error(`List evals failed: ${res.status}`)
  return res.json()
}

export async function listBaselines(): Promise<Record<string, Baseline>> {
  const res = await fetch(`${API_BASE}/evals/baselines`)
  if (!res.ok) throw new Error(`List baselines failed: ${res.status}`)
  return res.json()
}
