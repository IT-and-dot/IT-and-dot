export type AnalyticsMetrics = {
  preparations: number;
  comparisons: number;
  comparisons_with_conflicts: number;
  failed_jobs: number;
  retried_jobs: number;
  preparation_duration_ms: number;
  comparison_duration_ms: number;
  findings: number;
  conflicts: number;
  accepted: number;
  edited: number;
  rejected: number;
  review_duration_ms: number;
};

export type AnalyticsDay = AnalyticsMetrics & { day: string };

export type AnalyticsData = {
  totals: AnalyticsMetrics;
  days: AnalyticsDay[];
  models: {
    model: string;
    comparisons: number;
    comparisons_with_conflicts: number;
    comparison_duration_ms: number;
  }[];
};

export async function getAnalytics(projectId: string, days: number, signal: AbortSignal): Promise<AnalyticsData> {
  const response = await fetch(`/api/projects/${projectId}/analytics?days=${days}`, {
    signal, cache: "no-store",
  });
  if (!response.ok) throw new Error("Не удалось загрузить аналитику");
  return response.json();
}
