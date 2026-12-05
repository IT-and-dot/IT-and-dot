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

export type AnalyticsGranularity = "hour" | "day" | "week" | "month" | "year";
export type AnalyticsPeriod = { startDate: string; endDate: string };

export type AnalyticsBucket = AnalyticsMetrics & { start: string };

export type AnalyticsData = {
  totals: AnalyticsMetrics;
  granularity: AnalyticsGranularity;
  buckets: AnalyticsBucket[];
  models: {
    model: string;
    comparisons: number;
    comparisons_with_conflicts: number;
    comparison_duration_ms: number;
  }[];
};

export async function getAnalytics(
  projectId: string, period: AnalyticsPeriod, granularity: AnalyticsGranularity, signal: AbortSignal,
): Promise<AnalyticsData> {
  const query = new URLSearchParams({
    start_date: period.startDate, end_date: period.endDate, granularity,
  });
  const response = await fetch(`/api/projects/${projectId}/analytics?${query}`, {
    signal, cache: "no-store",
  });
  if (!response.ok) throw new Error("Не удалось загрузить аналитику");
  return response.json();
}
