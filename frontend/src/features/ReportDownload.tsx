import { useState } from "react";
import type { FormEvent } from "react";

import { getReport } from "../api/comparisons";
import type { ComparisonDetail, ReportFormat } from "../api/comparisons";
import { Icon } from "../components/Icon";

export function ReportDownload({ projectId, detail }: { projectId: string; detail: ComparisonDetail }) {
  const [format, setFormat] = useState<ReportFormat>("pdf");
  const [downloading, setDownloading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function download(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (downloading) return;
    setDownloading(true);
    setError(null);
    try {
      const blob = format === "json"
        ? new Blob([JSON.stringify(detail, null, 2)], { type: "application/json" })
        : await getReport(projectId, detail.id, format);
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `comparison-${detail.id}.${format}`;
      document.body.append(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (error) {
      setError(error instanceof Error ? error.message : "Не удалось скачать отчёт.");
    } finally {
      setDownloading(false);
    }
  }

  return (
    <section className="card report" aria-labelledby="report-title">
      <div className="section-heading">
        <div>
          <h2 id="report-title">Отчёт по сравнению</h2>
          <p className="muted">Выводы, цитаты, изображения и решения эксперта.</p>
        </div>
        <form className="report-actions" onSubmit={download}>
          <a className="button secondary" href="#analysis">Открыть находки</a>
          <select aria-label="Формат отчёта" value={format} disabled={downloading}
            onChange={(event) => {
              setFormat(event.target.value as ReportFormat);
              setError(null);
            }}>
            <option value="pdf">PDF</option>
            <option value="docx">Word (DOCX)</option>
            <option value="txt">TXT</option>
            <option value="json">JSON</option>
          </select>
          <button type="submit" className="button" disabled={downloading}>
            <Icon name="download" /> {downloading ? "Готовим отчёт…" : "Скачать отчёт"}
          </button>
        </form>
      </div>
      {error && <p className="error" role="alert">{error}</p>}
    </section>
  );
}
