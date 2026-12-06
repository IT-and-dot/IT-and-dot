import type { JobStatus } from "./documents";

type ComparedDocument = { id: string; name: string };

export type ComparisonRun = {
  id: string;
  created_at: string;
  analysis_date: string;
  ruleset_version: string;
  status: JobStatus;
  error: string | null;
  waiting_for_model: boolean;
  documents: ComparedDocument[];
};

type EvidenceLocation = {
  position: number;
  document: ComparedDocument;
  section_label: string | null;
  page_number: number | null;
  line_start: number | null;
  line_end: number | null;
};

export type ImageEvidence = EvidenceLocation & {
  image_url: string;
  highlight_regions: [number, number, number, number][];
};

export type Evidence = ImageEvidence | (EvidenceLocation & {
  quote: string;
  source_text: string;
  attribute?: string;
  value_label?: string | null;
});

export type FindingOutcome = "conflict" | "compatible" | "revision_changed" | "insufficient_data";
export type FindingKind = "numeric_value" | "measurement_units" | "date_or_duration" | "terminology"
  | "revision_reference" | "requirement_logic" | "drawing" | "photograph";
export type Severity = "low" | "medium" | "high";
export type ReviewDecision = "accepted" | "rejected" | "edited";

type ReviewInput = {
  decision: ReviewDecision;
  edited_proposal: string | null;
  comment: string | null;
  previous_review_id: string | null;
};

export type FindingReview = Omit<ReviewInput, "previous_review_id"> & {
  id: string;
  created_at: string;
};

export type Finding = {
  id: string;
  kind: FindingKind;
  outcome: FindingOutcome;
  severity: Severity | null;
  rule_code: string;
  explanation: string;
  proposed_change: string | null;
  requires_expert: boolean;
  cause_hypothesis: string | null;
  evidence: Evidence[];
  reviews: FindingReview[];
};

type DocumentAnalysis = {
  document_id: string;
  text_fragments: number;
  extracted_claims: number;
  images: number;
};

export type ComparisonDetail = ComparisonRun & {
  findings: Finding[];
  document_analysis: DocumentAnalysis[];
};
export type ReportFormat = "pdf" | "docx" | "txt" | "json";

function endpoint(projectId: string): string {
  return "/api/projects/" + encodeURIComponent(projectId) + "/comparisons";
}

async function parseResponse<T>(response: Response, fallback: string): Promise<T> {
  if (response.ok) return response.json();
  const payload = await response.json().catch(() => null);
  throw new Error(typeof payload?.detail === "string" ? payload.detail : fallback);
}

export async function listComparisons(projectId: string, signal: AbortSignal): Promise<ComparisonRun[]> {
  const response = await fetch(endpoint(projectId), { signal, cache: "no-store" });
  return parseResponse(response, "Не удалось загрузить историю сравнений.");
}

export async function getComparison(
  projectId: string, id: string, signal: AbortSignal,
): Promise<ComparisonDetail> {
  const response = await fetch(endpoint(projectId) + "/" + encodeURIComponent(id), {
    signal, cache: "no-store",
  });
  return parseResponse(response, "Не удалось загрузить результат сравнения.");
}

export async function getReport(
  projectId: string, comparisonId: string, format: Exclude<ReportFormat, "json">,
): Promise<Blob> {
  const url = endpoint(projectId) + "/" + encodeURIComponent(comparisonId) + "/report/" + format;
  const response = await fetch(url, { cache: "no-store" });
  if (response.ok) return response.blob();
  const payload = await response.json().catch(() => null);
  throw new Error(typeof payload?.detail === "string" ? payload.detail : "Не удалось скачать отчёт.");
}

export async function createComparison(projectId: string, documentIds: string[]): Promise<ComparisonRun> {
  const response = await fetch(endpoint(projectId), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ document_ids: documentIds }),
  });
  return parseResponse(response, "Не удалось запустить сравнение.");
}

export async function createReview(
  projectId: string, comparisonId: string, findingId: string, review: ReviewInput,
): Promise<FindingReview> {
  const url = endpoint(projectId) + "/" + encodeURIComponent(comparisonId)
    + "/findings/" + encodeURIComponent(findingId) + "/reviews";
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(review),
  });
  return parseResponse(response, "Не удалось сохранить решение.");
}
