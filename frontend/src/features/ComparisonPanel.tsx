import { useEffect, useState } from "react";
import type { FormEvent } from "react";

import { createComparison, getComparison, listComparisons } from "../api/comparisons";
import type { ComparisonDetail, ComparisonRun, Evidence, FindingOutcome } from "../api/comparisons";
import { originalUrl } from "../api/documents";
import type { JobStatus, ProjectDocument } from "../api/documents";

const jobLabels: Record<JobStatus, string> = {
  queued: "В очереди",
  running: "Сравниваем",
  succeeded: "Готово",
  failed: "Ошибка",
};

const outcomeLabels: Record<FindingOutcome, string> = {
  conflict: "Расхождение",
  compatible: "Совпадение",
  revision_changed: "Изменение редакции",
  insufficient_data: "Нужно проверить",
};

const dateFormat = new Intl.DateTimeFormat("ru-RU", { dateStyle: "medium", timeStyle: "medium" });

function pending(status: JobStatus) {
  return status === "queued" || status === "running";
}

function sourceLocation(source: Evidence): string {
  const parts: string[] = [];
  if (source.section_label) {
    parts.push(/^\d/.test(source.section_label) ? "п. " + source.section_label : source.section_label);
  }
  if (source.page_number !== null) parts.push("стр. " + source.page_number);
  if (source.line_start !== null) {
    parts.push(source.line_end !== null && source.line_start !== source.line_end
      ? "строки " + source.line_start + "–" + source.line_end
      : "строка " + source.line_start);
  }
  return parts.join(" · ");
}

function SourceCard({ projectId, source }: { projectId: string; source: Evidence }) {
  const offset = source.source_text.indexOf(source.quote);
  return (
    <li className="source-card">
      <strong>{source.document.name}</strong>
      <small>{sourceLocation(source)}</small>
      <blockquote>{source.quote}</blockquote>
      {offset >= 0 && source.source_text !== source.quote && (
        <details>
          <summary>Показать контекст</summary>
          <p className="source-context">
            {source.source_text.slice(0, offset)}
            <mark>{source.quote}</mark>
            {source.source_text.slice(offset + source.quote.length)}
          </p>
        </details>
      )}
      <a href={originalUrl(projectId, source.document.id)} download>
        Скачать оригинал
      </a>
    </li>
  );
}

function ComparisonResult({ projectId, detail }: { projectId: string; detail: ComparisonDetail }) {
  if (pending(detail.status)) return <p role="status">{jobLabels[detail.status]}…</p>;
  if (detail.status === "failed") return <p className="error" role="alert">{detail.error}</p>;

  const conflicts = detail.findings.filter(({ outcome }) => outcome === "conflict").length;
  return (
    <>
      <p className="comparison-count">
        {detail.findings.length
          ? "Найдено пар требований · " + detail.findings.length + " · Расхождений " + conflicts
          : "Сопоставимых числовых требований не найдено."}
      </p>
      {detail.findings.map((finding) => (
        <article className="finding" key={finding.id}>
          <div className="finding-header">
            <h3 data-outcome={finding.outcome}>{outcomeLabels[finding.outcome]}</h3>
            <code>{finding.rule_code}</code>
          </div>
          <p>{finding.explanation}</p>
          {finding.cause_hypothesis && <p><strong>Гипотеза.</strong> {finding.cause_hypothesis}</p>}
          <ol className="evidence-grid" aria-label="Источники">
            {finding.evidence.map((source) => (
              <SourceCard key={source.position} projectId={projectId} source={source} />
            ))}
          </ol>
        </article>
      ))}
    </>
  );
}

type Props = { projectId: string; documents: ProjectDocument[] };

export function ComparisonPanel({ projectId, documents }: Props) {
  const ready = documents.filter(({ status }) => status === "succeeded");
  const [picked, setPicked] = useState<string[]>([]);
  const [runs, setRuns] = useState<ComparisonRun[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [detail, setDetail] = useState<ComparisonDetail | null>(null);
  const [loadAttempt, setLoadAttempt] = useState(0);
  const [loadingRuns, setLoadingRuns] = useState(true);
  const [loadingError, setLoadingError] = useState<string | null>(null);
  const [detailError, setDetailError] = useState<{ id: string; message: string } | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const selected = picked.filter((id) => ready.some((document) => document.id === id));

  useEffect(() => {
    const request = new AbortController();
    let timer: number | undefined;
    async function refresh() {
      try {
        const signal = AbortSignal.any([request.signal, AbortSignal.timeout(6000)]);
        const items = await listComparisons(projectId, signal);
        if (request.signal.aborted) return;
        setLoadingRuns(false);
        setLoadingError(null);
        setRuns(items);
        setActiveId((id) => id ?? items[0]?.id ?? null);
        if (items.some(({ status }) => pending(status))) {
          timer = window.setTimeout(() => void refresh(), 2500);
        }
      } catch (error) {
        if (!request.signal.aborted) {
          setLoadingRuns(false);
          setLoadingError(error instanceof Error ? error.message : "Не удалось загрузить историю.");
        }
      }
    }

    void refresh();
    return () => {
      request.abort();
      window.clearTimeout(timer);
    };
  }, [projectId, loadAttempt]);

  const selectedStatus = runs.find(({ id }) => id === activeId)?.status;
  useEffect(() => {
    if (activeId === null) return;
    const request = new AbortController();
    const signal = AbortSignal.any([request.signal, AbortSignal.timeout(6000)]);
    void getComparison(projectId, activeId, signal).then((result) => {
      if (!request.signal.aborted) {
        setDetailError(null);
        setDetail(result);
      }
    }).catch((error: unknown) => {
      if (!request.signal.aborted) {
        setDetailError({
          id: activeId,
          message: error instanceof Error ? error.message : "Не удалось загрузить результат.",
        });
      }
    });
    return () => request.abort();
  }, [projectId, activeId, selectedStatus, loadAttempt]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (selected.length < 2 || submitting) return;
    setSubmitting(true);
    setSubmitError(null);
    try {
      const run = await createComparison(projectId, selected);
      setRuns((items) => [run, ...items.filter(({ id }) => id !== run.id)]);
      setActiveId(run.id);
      setLoadAttempt((attempt) => attempt + 1);
    } catch (error) {
      setSubmitError(error instanceof Error ? error.message : "Не удалось запустить сравнение.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <section aria-labelledby="comparison-title">
      <h2 id="comparison-title">Сравнение документов</h2>
      <form className="comparison-form" onSubmit={submit}>
        <fieldset>
          <legend>Выберите минимум два готовых документа</legend>
          {ready.map((document) => (
            <label key={document.id} className="comparison-option">
              <input
                type="checkbox"
                checked={picked.includes(document.id)}
                onChange={(event) => {
                  const checked = event.target.checked;
                  setPicked((ids) => checked ? [...ids, document.id] : ids.filter((id) => id !== document.id));
                }}
              />
              <span>{document.title || document.original_filename}</span>
            </label>
          ))}
          {!ready.length && <p>Готовых документов пока нет.</p>}
        </fieldset>
        <button type="submit" disabled={selected.length < 2 || submitting}>
          {submitting ? "Запускаем…" : "Запустить сравнение"}
        </button>
      </form>
      {submitError && <p className="error" role="alert">{submitError}</p>}
      {loadingRuns && <p role="status">Загружаем историю сравнений…</p>}
      {(loadingError || detailError?.id === activeId) && (
        <div>
          <p className="error" role="alert">{loadingError ?? detailError?.message}</p>
          <button type="button" onClick={() => setLoadAttempt((attempt) => attempt + 1)}>
            Обновить сравнения
          </button>
        </div>
      )}
      {runs.length > 0 && (
        <div className="comparison-history">
          <label htmlFor="active-comparison">История сравнений</label>
          <select
            id="active-comparison"
            value={activeId ?? ""}
            onChange={(event) => setActiveId(event.target.value)}
          >
            {runs.map((run) => (
              <option key={run.id} value={run.id}>
                {dateFormat.format(new Date(run.created_at))} · {run.documents.map(({ name }) => name).join(" + ")} · {jobLabels[run.status]}
              </option>
            ))}
          </select>
        </div>
      )}
      {activeId && (detail?.id === activeId ? (
        <ComparisonResult projectId={projectId} detail={detail} />
      ) : detailError?.id !== activeId && <p role="status">Загружаем сравнение…</p>)}
    </section>
  );
}
