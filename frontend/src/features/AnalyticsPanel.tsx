import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";

import { getAnalytics } from "../api/analytics";
import type { AnalyticsBucket, AnalyticsData, AnalyticsGranularity, AnalyticsMetrics, AnalyticsPeriod } from "../api/analytics";
import { ModelBenchmark } from "./ModelBenchmark";
import { Icon } from "../components/Icon";

const integer = new Intl.NumberFormat("ru-RU");
const decimal = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 1 });
const percent = new Intl.NumberFormat("ru-RU", { style: "percent", maximumFractionDigits: 1 });
const moscow = "Europe/Moscow";
const shortDate = new Intl.DateTimeFormat("ru-RU", { day: "numeric", month: "short", timeZone: moscow });
const fullDate = new Intl.DateTimeFormat("ru-RU", { day: "numeric", month: "long", year: "numeric", timeZone: moscow });
const clockTime = new Intl.DateTimeFormat("ru-RU", { hour: "2-digit", minute: "2-digit", timeZone: moscow });
const monthYear = new Intl.DateTimeFormat("ru-RU", { month: "short", year: "numeric", timeZone: moscow });
const yearOnly = new Intl.DateTimeFormat("ru-RU", { year: "numeric", timeZone: moscow });

const dayMs = 86_400_000;
const minDate = "1970-01-01";
const moscowDay = new Intl.DateTimeFormat("en", {
  timeZone: moscow, year: "numeric", month: "2-digit", day: "2-digit",
});

function todayInMoscow() {
  const parts = Object.fromEntries(moscowDay.formatToParts().map(({ type, value }) => [type, value]));
  return `${parts.year}-${parts.month}-${parts.day}`;
}

function initialPeriod(): AnalyticsPeriod {
  const endDate = todayInMoscow();
  const startDate = new Date(Date.parse(endDate) - 29 * dayMs).toISOString().slice(0, 10);
  return { startDate, endDate };
}

const granularities: Record<AnalyticsGranularity, { label: string; title: string; maxDays: number }> = {
  hour: { label: "Час", title: "Сравнения по часам", maxDays: 7 },
  day: { label: "День", title: "Сравнения по дням", maxDays: 365 },
  week: { label: "Неделя", title: "Сравнения по неделям", maxDays: 1095 },
  month: { label: "Месяц", title: "Сравнения по месяцам", maxDays: 1095 },
  year: { label: "Год", title: "Сравнения по годам", maxDays: 1095 },
};

function bucketLabel(value: string, granularity: AnalyticsGranularity, detailed = false) {
  const date = new Date(value);
  const day = (detailed ? fullDate : shortDate).format(date);
  switch (granularity) {
    case "hour": return `${day}, ${clockTime.format(date)}`;
    case "week": return detailed ? `Неделя с ${day}` : day;
    case "month": return monthYear.format(date);
    case "year": return yearOnly.format(date);
    default: return day;
  }
}

function averageDuration(total: number, count: number) {
  if (!count) return "—";
  const seconds = total / count / 1000;
  if (seconds < 1) return `${integer.format(seconds * 1000)} мс`;
  if (seconds < 60) return `${decimal.format(seconds)} с`;
  if (seconds < 3600) return `${decimal.format(seconds / 60)} мин`;
  if (seconds < 86400) return `${decimal.format(seconds / 3600)} ч`;
  return `${decimal.format(seconds / 86400)} дн.`;
}

function conflictRate(conflicts: number, comparisons: number) {
  return comparisons ? `${decimal.format(conflicts / comparisons * 100)}%` : "—";
}

function Timeline({ values, granularity }: { values: AnalyticsBucket[]; granularity: AnalyticsGranularity }) {
  const [picked, setPicked] = useState<string | null>(null);
  const scrollArea = useRef<HTMLDivElement>(null);
  const current = values.find((item) => item.start === picked)
    ?? values.slice().reverse().find((item) => item.comparisons > 0) ?? values[values.length - 1];
  const max = Math.max(1, ...values.map((item) => item.comparisons));
  const title = granularities[granularity].title;

  useEffect(() => {
    const area = scrollArea.current;
    const bar = area?.querySelector('[aria-pressed="true"]');
    if (!area || !bar) return;
    const distance = bar.getBoundingClientRect().right - area.getBoundingClientRect().right;
    if (distance > 0) area.scrollLeft += distance + 36;
  }, [values]);

  return (
    <section className="analytics-card analytics-timeline" aria-label={title}>
      <div className="analytics-card-heading">
        <h2>{title}</h2>
        <span className="analytics-subtle">Московское время</span>
      </div>
      <div className="analytics-chart-key">
        <span><i data-series="regular" />Без найденных расхождений</span>
        <span><i data-series="conflict" />С расхождениями</span>
      </div>
      <div className="analytics-chart-scroll" ref={scrollArea}>
        <div className="analytics-chart-area" style={{ minWidth: values.length * (granularity === "hour" ? 22 : 12) }}>
          <div className="analytics-chart" aria-label="Выберите интервал, чтобы увидеть количество сравнений">
            {values.map((item, index) => {
              const showDate = index === 0 || index === values.length - 1
                || (index % Math.ceil(values.length / 5) === 0 && index < values.length - Math.ceil(values.length / 10));
              return (
                <button key={item.start} type="button" className="analytics-chart-bucket"
                  aria-pressed={current.start === item.start}
                  aria-label={`${bucketLabel(item.start, granularity, true)}, сравнений ${item.comparisons}, с расхождениями ${item.comparisons_with_conflicts}`}
                  onPointerEnter={() => setPicked(item.start)} onFocus={() => setPicked(item.start)}
                  onClick={() => setPicked(item.start)}>
                  <span className="analytics-bar" aria-hidden="true">
                    <span data-series="conflict" style={{ height: `${item.comparisons_with_conflicts / max * 100}%` }} />
                    <span data-series="regular"
                      style={{ height: `${(item.comparisons - item.comparisons_with_conflicts) / max * 100}%` }} />
                  </span>
                  {showDate && <span className="analytics-axis-label" aria-hidden="true">
                    {bucketLabel(item.start, granularity)}
                  </span>}
                </button>
              );
            })}
          </div>
        </div>
      </div>
      <p className="analytics-chart-detail">
        <strong>{bucketLabel(current.start, granularity, true)}</strong>
        <span>Сравнений {integer.format(current.comparisons)}</span>
        <span>С расхождениями {integer.format(current.comparisons_with_conflicts)}</span>
      </p>
    </section>
  );
}

function ReviewBreakdown({ totals }: { totals: AnalyticsMetrics }) {
  const decisions = totals.accepted + totals.edited + totals.rejected;
  const rows = [
    { label: "Принято", count: totals.accepted, color: "accepted" },
    { label: "Свой вариант", count: totals.edited, color: "edited" },
    { label: "Отклонено", count: totals.rejected, color: "rejected" },
  ];
  return (
    <section className="analytics-card">
      <div className="analytics-card-heading"><h2>Решения экспертов</h2><Icon name="results" /></div>
      {decisions === 0 ? <p className="analytics-subtle">За выбранный период решений ещё нет.</p> : (
        <>
          <p className="analytics-review-total">Всего решений за период — {integer.format(decisions)}</p>
          <ul className="analytics-breakdown">
            {rows.map(({ label, count, color }) => (
              <li key={color}>
                <span>{label}</span>
                <span className="analytics-review-value">
                  <strong>{percent.format(count / decisions)}</strong>
                  <span>({integer.format(count)})</span>
                </span>
                <span className="analytics-breakdown-track" aria-hidden="true">
                  <i data-series={color} style={{ width: `${count / decisions * 100}%` }} />
                </span>
              </li>
            ))}
          </ul>
          <dl className="analytics-review-time">
            <dt>Среднее время до решения</dt>
            <dd>{averageDuration(totals.review_duration_ms, decisions)}</dd>
          </dl>
        </>
      )}
    </section>
  );
}

function Dashboard({ data }: { data: AnalyticsData }) {
  const { totals } = data;
  return (
    <>
      <dl className="analytics-kpis">
        <div><dt>Документов подготовлено</dt><dd>{integer.format(totals.preparations)}</dd></div>
        <div><dt>Сравнений завершено</dt><dd>{integer.format(totals.comparisons)}</dd></div>
        <div><dt>Сравнений с расхождениями</dt>
          <dd>{conflictRate(totals.comparisons_with_conflicts, totals.comparisons)}</dd>
          <small>{integer.format(totals.comparisons_with_conflicts)} из {integer.format(totals.comparisons)}</small>
        </div>
        <div><dt>Расхождений найдено</dt><dd>{integer.format(totals.conflicts)}</dd>
          <small>из {integer.format(totals.findings)} находок</small>
        </div>
      </dl>
      <Timeline values={data.buckets} granularity={data.granularity} />
      <div className="analytics-columns">
        <section className="analytics-card">
          <div className="analytics-card-heading">
            <h2>
              Время обработки{" "}
              <span className="analytics-heading-note">(среднее время от постановки задания до завершения)</span>
            </h2>
            <Icon name="clock" />
          </div>
          <dl className="analytics-detail-list">
            <div><dt>Подготовка документа</dt>
              <dd>{averageDuration(totals.preparation_duration_ms, totals.preparations)}</dd></div>
            <div><dt>Сравнение документов</dt>
              <dd>{averageDuration(totals.comparison_duration_ms, totals.comparisons)}</dd></div>
          </dl>
        </section>
        <ReviewBreakdown totals={totals} />
      </div>
    </>
  );
}

export function AnalyticsPanel({ projectId }: { projectId: string }) {
  const [query, setQuery] = useState(() => ({
    period: initialPeriod(), granularity: "day" as AnalyticsGranularity,
  }));
  const [period, setPeriod] = useState(query.period);
  const [granularity, setGranularity] = useState(query.granularity);
  const [data, setData] = useState<AnalyticsData>();
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(6000)]);
    void getAnalytics(projectId, query.period, query.granularity, signal).then((result) => {
      if (!controller.signal.aborted) setData(result);
    }).catch(() => {
      if (!controller.signal.aborted) setFailed(true);
    });
    return () => controller.abort();
  }, [projectId, query]);

  const maxDate = todayInMoscow();
  const days = (Date.parse(period.endDate) - Date.parse(period.startDate)) / dayMs + 1;
  const periodError = period.startDate && period.endDate && (
    period.startDate > period.endDate ? "Дата начала должна быть не позже даты окончания."
      : days > granularities[granularity].maxDays ? "Сократите период или выберите более крупную гранулярность."
      : ""
  );
  const changed = period.startDate !== query.period.startDate
    || period.endDate !== query.period.endDate || granularity !== query.granularity;

  function refresh(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (periodError) return;
    setFailed(false);
    setData(undefined);
    setQuery({ period, granularity });
  }

  return (
    <section className="analytics-dashboard" aria-label="Аналитика проекта">
      <h2 className="analytics-project-title">Статистика выбранного проекта</h2>
      <form className="analytics-toolbar" onSubmit={refresh}>
        <div className="analytics-filters">
          <fieldset className="analytics-period">
            <legend>Период</legend>
            <div className="analytics-period-dates">
              <label className="field">
                <span>С</span>
                <input type="date" aria-label="Начало периода" required min={minDate} max={maxDate}
                  value={period.startDate}
                  onChange={(event) => setPeriod({ ...period, startDate: event.target.value })} />
              </label>
              <label className="field">
                <span>По</span>
                <input type="date" aria-label="Конец периода" required min={minDate} max={maxDate}
                  value={period.endDate}
                  onChange={(event) => setPeriod({ ...period, endDate: event.target.value })} />
              </label>
            </div>
          </fieldset>
          <label className="field">
            <span>Гранулярность</span>
            <span className="select-field">
              <Icon name="chart" />
              <select value={granularity} onChange={(event) => setGranularity(event.target.value as AnalyticsGranularity)}>
                {Object.entries(granularities).map(([id, option]) => (
                  <option key={id} value={id}>{option.label}</option>
                ))}
              </select>
            </span>
          </label>
        </div>
        <button type="submit" className="button secondary" disabled={Boolean(periodError)}>
          {changed ? "Применить" : "Обновить"}
        </button>
        {periodError && <p className="error analytics-period-error" role="alert">{periodError}</p>}
      </form>
      {failed && <p className="state-card error" role="alert">Аналитика временно недоступна. Попробуйте обновить данные.</p>}
      {!data && !failed && <p className="state-card" role="status">Загружаем аналитику…</p>}
      {data && (
        Object.values(data.totals).some(Boolean)
          ? <Dashboard key={`${query.period.startDate}:${query.period.endDate}:${query.granularity}`} data={data} />
          : <p className="state-card">За выбранный период событий пока нет.</p>
      )}
      <ModelBenchmark />
    </section>
  );
}
