import { useEffect, useState } from "react";
import type { FormEvent } from "react";

import { createComparison, getComparison, listComparisons } from "../api/comparisons";
import type {
  ComparisonDetail, ComparisonRun, Evidence, Finding, FindingKind, FindingOutcome, FindingReview, ImageEvidence,
} from "../api/comparisons";
import { originalUrl } from "../api/documents";
import type { JobStatus, ProjectDocument } from "../api/documents";
import { Icon } from "../components/Icon";
import { Metrics } from "../components/Metrics";
import type { WorkspaceView } from "../pages/ProjectsPage";
import { canReview, FindingReviewForm, ReviewJournal } from "./FindingReviews";
import { ReportDownload } from "./ReportDownload";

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

const kindLabels: Record<FindingKind, string> = {
  numeric_value: "Числовое значение",
  measurement_units: "Единицы измерения",
  date_or_duration: "Даты и сроки",
  terminology: "Терминология",
  revision_reference: "Ссылки на редакции",
  requirement_logic: "Логика требований",
  drawing: "Чертёж",
  photograph: "Фотография",
};

const dateFormat = new Intl.DateTimeFormat("ru-RU", { dateStyle: "medium", timeStyle: "medium" });
const quantityPattern = /^([+-]?\d+(?:[.,]\d+)?)\s+([\p{L}%°]\S*(?:\s+\S+)*)$/u;
const durationUnits = new Map([
  ["ч", "hour"],
  ["дн.", "day"],
  ["нед.", "week"],
  ["мес.", "month"],
  ["г.", "year"],
]);
const durationQuoteUnits = new Map([
  ["ч", "ч\\.?|час(?:а|ов)?"],
  ["дн.", "дн?\\.?|день|дня|дней|сутки|суток"],
  ["нед.", "нед\\.?|недел(?:я|и|ь|ю)"],
  ["мес.", "мес\\.?|месяц(?:а|ев)?"],
  ["г.", "г\\.?|год(?:а|ов)?|лет"],
]);
const scalarPattern = /^([+−-]?\d+(?:[.,]\d+)?)(?:\s+([^\d]+))?$/u;

function findingOutcomeLabel({ kind, outcome }: Finding): string {
  if ((kind === "drawing" || kind === "photograph") && outcome === "insufficient_data") {
    return "Недостаточно данных";
  }
  return outcomeLabels[outcome];
}

function findingTitle(finding: Finding): string {
  const source = finding.evidence.find((item) => "quote" in item);
  const attribute = source?.attribute?.trim();
  return attribute ? attribute.charAt(0).toLocaleUpperCase("ru") + attribute.slice(1) : kindLabels[finding.kind];
}

function comparisonConclusion(finding: Finding): string {
  if (finding.rule_code !== "different_numeric_values" || finding.outcome !== "conflict"
    || finding.kind !== "date_or_duration" || finding.evidence.length !== 2) {
    return finding.explanation;
  }

  const [first, second] = finding.evidence.map((source) => (
    "quote" in source ? source.value_label?.match(quantityPattern) : undefined
  ));
  if (!first || !second || first[2] !== second[2]) return finding.explanation;

  const unit = durationUnits.get(first[2]);
  const from = Number(first[1]);
  const to = Number(second[1]);
  if (!unit || !Number.isSafeInteger(from) || !Number.isSafeInteger(to) || Math.min(from, to) < 0 || from === to) {
    return finding.explanation;
  }

  const difference = new Intl.NumberFormat("ru-RU", { style: "unit", unit, unitDisplay: "long" })
    .format(Math.abs(from - to));
  return `При одинаковых условиях сроки отличаются на ${difference}.`;
}

function differingQuoteValues(finding: Finding): Map<number, RegExpMatchArray> {
  const highlights = new Map<number, RegExpMatchArray>();
  const [first, second] = finding.evidence;
  if (finding.outcome !== "conflict" || finding.evidence.length !== 2
    || !("quote" in first) || !("quote" in second)) return highlights;

  const values = [first, second].map((source) => source.value_label?.trim().match(scalarPattern));
  const [leftValue, rightValue] = values;
  if (!leftValue || !rightValue) return highlights;

  const normalizeNumber = (value: string) => value.replace("−", "-").replace(",", ".");
  const normalizeUnit = (unit?: string) => (unit ?? "").toLocaleLowerCase("ru").replace(/\s+/gu, " ");
  if (Number(normalizeNumber(leftValue[1])) === Number(normalizeNumber(rightValue[1]))
    && normalizeUnit(leftValue[2]) === normalizeUnit(rightValue[2])) return highlights;

  const matches = [first, second].map((source, index) => {
    const [, number, unit] = index === 0 ? leftValue : rightValue;
    const numberPattern = normalizeNumber(number).replace(/^-/, "[-−]").replace(/^\+/, "\\+").replace(".", "[.,]");
    const escapedUnit = normalizeUnit(unit).replace(/[.*+?^${}()|[\]\\]/g, "\\$&").replace(/ /g, "\\s+");
    const unitPattern = durationQuoteUnits.get(normalizeUnit(unit)) ?? escapedUnit;
    const quantity = unitPattern ? `${numberPattern}\\s*(?:${unitPattern})` : numberPattern;
    const pattern = new RegExp(`(?<![\\p{L}\\d.,+−-])${quantity}(?![\\p{L}\\d]|[.,]\\d)`, "giu");
    const [match, duplicate] = source.quote.matchAll(pattern);
    return duplicate ? undefined : match;
  });
  if (matches[0] && matches[1]) {
    highlights.set(first.position, matches[0]);
    highlights.set(second.position, matches[1]);
  }
  return highlights;
}

function pending(status: JobStatus) {
  return status === "queued" || status === "running";
}

function sourceLocation(source: Evidence, context = ""): string {
  const parts: string[] = [];
  const section = source.section_label;
  const contextSection = context.match(/^\s*(?:п\.?\s*|§\s*)?(\d+(?:\.\d+)*)(?:[.)])?\s+\S/i)?.[1];
  if (section && section.replace(/^(?:п\.?\s*|§\s*)/i, "") !== contextSection) {
    parts.push(/^\d/.test(section) ? "п. " + section : section);
  }
  if (source.page_number !== null) parts.push("стр. " + source.page_number);
  if (source.line_start !== null) {
    parts.push(source.line_end !== null && source.line_start !== source.line_end
      ? "строки " + source.line_start + "–" + source.line_end
      : "строка " + source.line_start);
  }
  return parts.join(" · ");
}

function VisualSource({ source, showHighlights }: { source: ImageEvidence; showHighlights: boolean }) {
  const [unavailable, setUnavailable] = useState(false);
  const regions = source.highlight_regions;
  if (unavailable) return <p className="error">Не удалось загрузить изображение.</p>;
  return (
    <figure className="visual-source">
      <div className="image-with-regions">
        <img src={source.image_url} alt={"Изображение из файла " + source.document.name} loading="lazy"
          onError={() => setUnavailable(true)} />
        {showHighlights && regions.map(([x, y, width, height], index) => (
          <span key={index} className="image-change" aria-hidden="true"
            style={{ left: x * 100 + "%", top: y * 100 + "%", width: width * 100 + "%", height: height * 100 + "%" }} />
        ))}
      </div>
      {showHighlights && regions.length > 0 && <figcaption>Выделено областей: {regions.length}</figcaption>}
    </figure>
  );
}

function SourceCard({ projectId, source, showHighlights, showValue, quoteValue }: {
  projectId: string; source: Evidence; showHighlights: boolean; showValue: boolean; quoteValue?: RegExpMatchArray;
}) {
  const image = "image_url" in source;
  const offset = image ? -1 : source.source_text.indexOf(source.quote);
  const hasContext = !image && offset >= 0 && source.source_text !== source.quote;
  const location = sourceLocation(source, hasContext ? source.source_text : "");
  const value = !image && showValue ? source.value_label : null;
  const quantity = value?.match(quantityPattern);
  const quote = !image && (quoteValue?.index !== undefined ? <>
    {source.quote.slice(0, quoteValue.index)}
    <mark className="source-difference">{quoteValue[0]}</mark>
    {source.quote.slice(quoteValue.index + quoteValue[0].length)}
  </> : source.quote);
  return (
    <li className="source-card">
      <div className="source-heading">
        <Icon name="file" />
        <div><strong>{source.document.name}</strong>{image && location && <small>{location}</small>}</div>
      </div>
      {value && <p className="source-value">{quantity ? <>{quantity[1]} <span>{quantity[2]}</span></> : value}</p>}
      {image ? <VisualSource source={source} showHighlights={showHighlights} /> : <blockquote>{quote}</blockquote>}
      {!image && (location || hasContext) && (
        <details className="source-disclosure">
          <summary>
            <span className="context-show">Показать контекст</span>
            <span className="context-hide">Скрыть контекст</span>
          </summary>
          <div className="source-excerpt">
            {location && <small>{location}</small>}
            {hasContext && (
              <p className="source-context">
                {source.source_text.slice(0, offset)}
                {quote}
                {source.source_text.slice(offset + source.quote.length)}
              </p>
            )}
          </div>
        </details>
      )}
      <a className="original-link" href={originalUrl(projectId, source.document.id)} download
        aria-label={"Скачать оригинал " + source.document.name}>
        <Icon name="download" /> Скачать оригинал
      </a>
    </li>
  );
}

function Cause({ finding, projectId }: { finding: Finding; projectId: string }) {
  const hypothesis = finding.cause_hypothesis?.trim();
  const match = hypothesis?.match(/^([\s\S]+)\nОснование в источнике №\s*(\d+)\n«([\s\S]+)»$/);
  const source = match && finding.evidence.find((item) => item.position === Number(match[2]) && "quote" in item);

  return (
    <section className="finding-advice">
      <h3>Возможная причина</h3>
      {hypothesis ? (
        <p className="cause-hypothesis"><strong>Гипотеза.</strong> {match?.[1] ?? hypothesis}</p>
      ) : <p className="muted">Причина не установлена.</p>}
      {match && (
        <details>
          <summary>Цитата-основание</summary>
          <blockquote>{match[3]}</blockquote>
          {source && <a className="original-link" href={originalUrl(projectId, source.document.id)} download>
            <Icon name="download" /> {source.document.name}
          </a>}
        </details>
      )}
    </section>
  );
}

type ReviewHandlers = {
  onSaved: (findingId: string, review: FindingReview) => void;
  onReload: () => void;
};

function FindingDetail({ projectId, comparisonId, finding, onSaved, onReload }: ReviewHandlers & {
  projectId: string; comparisonId: string; finding: Finding;
}) {
  const [showHighlights, setShowHighlights] = useState(true);
  const reviewable = canReview(finding);
  const proposal = finding.proposed_change?.trim();
  const showAdvice = reviewable || !!finding.cause_hypothesis;
  const quoteValues = differingQuoteValues(finding);
  const hasHighlights = finding.evidence.some((source) => "image_url" in source && source.highlight_regions.length > 0);
  return (
    <article className="card finding">
      <div className="finding-header">
        <h2>{findingTitle(finding)}</h2>
        <span className="status" data-status={finding.outcome}>{findingOutcomeLabel(finding)}</span>
      </div>
      {hasHighlights && (
        <label className="visual-toggle">
          <input type="checkbox" checked={showHighlights} onChange={(event) => setShowHighlights(event.target.checked)} />
          Подсветить отличия
        </label>
      )}
      {finding.evidence.length > 0 && (
        <ol className="evidence-grid" aria-label="Источники">
          {finding.evidence.map((source) => <SourceCard key={source.position} projectId={projectId} source={source}
            showHighlights={showHighlights} showValue={finding.outcome !== "insufficient_data"}
            quoteValue={quoteValues.get(source.position)} />)}
        </ol>
      )}
      <section className="finding-explanation finding-logic">
        <h3>Логика решения</h3>
        <p className="finding-conclusion">{comparisonConclusion(finding)}</p>
        {finding.rule_code === "llm_comparison" ? <small>Вывод языковой модели</small> : (
          <div className="comparison-rule">
            <span>Правило сравнения</span>
            <code>{finding.rule_code}</code>
          </div>
        )}
      </section>
      {showAdvice && (
        <div className="finding-advice-grid">
          <Cause finding={finding} projectId={projectId} />
          {reviewable && <section className="finding-advice">
            <h3>Предложение по унификации</h3>
            {proposal
              ? <p className="review-text">{proposal}</p>
              : <p className="muted">Готовой формулировки пока нет. Эксперт может указать свою.</p>}
          </section>}
        </div>
      )}
      {reviewable && (
        <FindingReviewForm projectId={projectId} comparisonId={comparisonId} finding={finding}
          onSaved={(review) => onSaved(finding.id, review)} onReload={onReload} />
      )}
    </article>
  );
}

function ComparisonLimitNotice({ detail }: { detail: ComparisonDetail }) {
  if (!detail.findings.length) {
    return <p className="state-card"><strong>Недостаточно данных.</strong> Сопоставимых требований и изображений не найдено.</p>;
  }

  const hasText = detail.document_analysis.some(({ text_fragments }) => text_fragments > 0);
  const hasTextFindings = detail.findings.some(({ evidence }) =>
    evidence.some((source) => "quote" in source)
  );
  return hasText && !hasTextFindings
    ? <p className="state-card"><strong>Недостаточно данных для сравнения текста.</strong> Сопоставимых требований нет.</p>
    : null;
}

function Findings({ projectId, detail, onSaved, onReload }: ReviewHandlers & {
  projectId: string; detail: ComparisonDetail;
}) {
  const [pickedId, setPickedId] = useState<string | null>(null);
  const [type, setType] = useState("");
  const [outcome, setOutcome] = useState("");
  const findings = detail.findings;
  const types = [...new Set(findings.map(({ kind }) => kind))];
  const visible = findings.filter((finding) => (!type || finding.kind === type)
    && (!outcome || finding.outcome === outcome));
  const selected = visible.find(({ id }) => id === pickedId) ?? visible[0];

  return (
    <>
      <ComparisonLimitNotice detail={detail} />
      {findings.length > 0 && <section className="card findings-index" aria-labelledby="findings-title">
        <div className="section-heading">
          <h2 id="findings-title">Результаты анализа</h2>
          <span className="count-pill">Находок · {findings.length}</span>
        </div>
        <div className="finding-filters">
          <label className="field">
            <span>Тип требования</span>
            <select value={type} onChange={(event) => setType(event.target.value)}>
              <option value="">Все типы</option>
              {types.map((kind) => <option key={kind} value={kind}>{kindLabels[kind]}</option>)}
            </select>
          </label>
          <label className="field">
            <span>Вывод</span>
            <select value={outcome} onChange={(event) => setOutcome(event.target.value)}>
              <option value="">Все выводы</option>
              {Object.entries(outcomeLabels).map(([id, label]) => <option key={id} value={id}>{label}</option>)}
            </select>
          </label>
        </div>
        <div className="finding-list" aria-label="Находки">
          {visible.map((finding) => (
            <button type="button" className="finding-choice" key={finding.id}
              aria-pressed={finding.id === selected?.id} onClick={() => setPickedId(finding.id)}>
              <span className="status" data-status={finding.outcome}>{findingOutcomeLabel(finding)}</span>
              <strong>{findingTitle(finding)}</strong>
              <small>{finding.evidence.map(({ document }) => document.name).join(" · ")}</small>
            </button>
          ))}
        </div>
        {!visible.length && <p className="muted">По этим фильтрам ничего не найдено.</p>}
      </section>}
      {selected && <FindingDetail key={selected.id} projectId={projectId} comparisonId={detail.id}
        finding={selected} onSaved={onSaved} onReload={onReload} />}
    </>
  );
}

type Props = { projectId: string; documents: ProjectDocument[]; view: WorkspaceView };

export function ComparisonPanel({ projectId, documents, view }: Props) {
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
  const [composerOpen, setComposerOpen] = useState(false);
  const selected = picked.filter((id) => ready.some((document) => document.id === id));
  const showRuns = view !== "documents";
  const showComposer = runs.length === 0 || composerOpen;

  useEffect(() => {
    if (!showRuns) return;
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
        setActiveId((id) => items.some((item) => item.id === id) ? id : items[0]?.id ?? null);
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
  }, [projectId, loadAttempt, showRuns]);

  const selectedRun = runs.find(({ id }) => id === activeId);
  const selectedStatus = selectedRun?.status;
  useEffect(() => {
    if (activeId === null || !showRuns) return;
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
  }, [projectId, activeId, selectedStatus, loadAttempt, showRuns]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (selected.length < 2 || submitting) return;
    setSubmitting(true);
    setSubmitError(null);
    setComposerOpen(true);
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

  if (!showRuns) return null;

  const active = activeId && detail?.id === activeId ? detail : null;
  const error = loadingError ?? (detailError?.id === activeId ? detailError?.message : null);

  return (
    <>
      <div className={view === "analysis" ? "card analysis-controls" : undefined}>
        {runs.length > 0 && (
          <section className={view === "analysis" ? "history" : "card history"} aria-labelledby="history-title">
            <div className="section-heading">
              <h2 id="history-title">История сравнений</h2>
              {active && (view !== "analysis" || active.status !== "succeeded") && (
                <span className="status" data-status={active.status}>{jobLabels[active.status]}</span>
              )}
            </div>
            <div className="history-run-controls">
              <label className="field">
                <span>Запуск</span>
                <span className="select-field">
                  <Icon name="clock" />
                  <select id="active-comparison" value={activeId ?? ""} onChange={(event) => setActiveId(event.target.value)}>
                    {runs.map((run) => (
                      <option key={run.id} value={run.id}>
                        {run.documents.map(({ name }) => name).join(" + ")} · {dateFormat.format(new Date(run.created_at))} · {jobLabels[run.status]}
                      </option>
                    ))}
                  </select>
                  {selectedRun && (
                    <span className="comparison-select-preview" aria-hidden="true">
                      <strong>{selectedRun.documents.map(({ name }) => name).join(" + ")}</strong>
                      <time dateTime={selectedRun.created_at}>{dateFormat.format(new Date(selectedRun.created_at))}</time>
                    </span>
                  )}
                </span>
              </label>
              {view === "analysis" && (
                <button type="button" className="button secondary" aria-expanded={showComposer}
                  aria-controls="comparison-form" disabled={submitting}
                  onClick={() => setComposerOpen((open) => !open)}>
                  {showComposer ? "Свернуть" : <><Icon name="plus" /> Новое сравнение</>}
                </button>
              )}
            </div>
            {activeId && !active && !error && <p role="status">Загружаем сравнение…</p>}
            {active && pending(active.status) && <p role="status">{jobLabels[active.status]}…</p>}
            {active?.status === "failed" && <p className="error" role="alert">{active.error || "Не удалось завершить сравнение."}</p>}
          </section>
        )}
        {view === "analysis" && (
          <section className="comparison-composer" aria-labelledby="comparison-title" hidden={!showComposer}>
            <div className="section-heading">
              <h2 id="comparison-title">Новое сравнение</h2>
              <span className="count-pill">Выбрано · {selected.length}</span>
            </div>
            <form id="comparison-form" className="comparison-form" onSubmit={submit}>
              <fieldset>
                <legend>Выберите минимум два готовых документа</legend>
                <div className="document-choice-grid">
                  {ready.map((document) => (
                    <label key={document.id} className="comparison-option">
                      <input type="checkbox" checked={picked.includes(document.id)} onChange={(event) => {
                        const checked = event.target.checked;
                        setPicked((ids) => checked ? [...ids, document.id] : ids.filter((id) => id !== document.id));
                      }} />
                      <span>{document.title || document.original_filename}</span>
                      <small>{document.file_format.toUpperCase()}</small>
                    </label>
                  ))}
                </div>
                {ready.length < 2 && <p className="muted">Для запуска нужны два готовых файла. <a href="#documents">К документам</a></p>}
              </fieldset>
              <button type="submit" className="button" disabled={selected.length < 2 || submitting}>
                <Icon name="analysis" /> {submitting ? "Запускаем…" : "Запустить сравнение"}
              </button>
            </form>
            {submitError && <p className="error" role="alert">{submitError}</p>}
          </section>
        )}

      </div>
      {loadingRuns && <p className="state-card" role="status">Загружаем историю сравнений…</p>}
      {error && (
        <div className="state-card">
          <p className="error" role="alert">{error}</p>
          <button type="button" className="button secondary" onClick={() => setLoadAttempt((attempt) => attempt + 1)}>
            Обновить сравнения
          </button>
        </div>
      )}
      {!loadingRuns && !error && !runs.length && view === "results" && (
        <div className="state-card"><p>Здесь появятся запуски сравнения.</p>
          <a className="button" href="#analysis">К анализу <Icon name="arrow" /></a>
        </div>
      )}
      {active?.status === "succeeded" && (view === "analysis" ? (
        <Findings key={active.id} projectId={projectId} detail={active}
          onReload={() => setLoadAttempt((attempt) => attempt + 1)}
          onSaved={(findingId, review) => {
            setDetail((current) => current?.id === active.id ? {
              ...current,
              findings: current.findings.map((item) => item.id === findingId
                && !item.reviews.some(({ id }) => id === review.id)
                ? { ...item, reviews: [...item.reviews, review] }
                : item),
            } : current);
            setLoadAttempt((attempt) => attempt + 1);
          }} />
      ) : (
        <>
          <Metrics items={[
            { label: "Документов в сравнении", value: active.documents.length, icon: "documents", accent: true },
            { label: "Найдено расхождений", value: active.findings.filter(({ outcome }) => outcome === "conflict").length, icon: "warning" },
            { label: "Ожидают решения", value: active.findings.filter((finding) => canReview(finding) && !finding.reviews.length).length, icon: "analysis" },
          ]} />
          <ComparisonLimitNotice detail={active} />
          <ReviewJournal findings={active.findings} describe={findingTitle} />
          <ReportDownload key={projectId + "/" + active.id} projectId={projectId} detail={active} />
        </>
      ))}
    </>
  );
}
