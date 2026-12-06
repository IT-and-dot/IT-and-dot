export type JobStatus = "queued" | "running" | "succeeded" | "failed";

export type ProjectDocument = {
  id: string;
  title: string | null;
  original_filename: string;
  file_format: "pdf" | "docx" | "txt" | "md";
  uploaded_at: string;
  status: JobStatus | null;
  preparation_error: string | null;
  waiting_for_model: boolean;
};

function endpoint(projectId: string): string {
  return "/api/projects/" + encodeURIComponent(projectId) + "/documents";
}

export async function listDocuments(
  projectId: string,
  signal: AbortSignal,
): Promise<ProjectDocument[]> {
  const response = await fetch(endpoint(projectId), { signal, cache: "no-store" });
  if (!response.ok) throw new Error("Не удалось загрузить реестр.");
  return response.json();
}

export async function uploadDocument(projectId: string, file: File): Promise<void> {
  const body = new FormData();
  body.set("file", file);
  const response = await fetch(endpoint(projectId), { method: "POST", body });
  if (response.ok) return;
  if (response.status === 413) throw new Error("Файл превышает допустимый размер.");

  const payload = await response.json().catch(() => null);
  const detail = payload?.detail;
  throw new Error(typeof detail === "string" ? detail : "Не удалось загрузить файл.");
}

export function originalUrl(projectId: string, documentId: string): string {
  return endpoint(projectId) + "/" + encodeURIComponent(documentId) + "/download";
}
