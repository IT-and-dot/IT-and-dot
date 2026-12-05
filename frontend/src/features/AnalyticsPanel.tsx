import { useEffect, useState } from "react";

import { getAnalytics } from "../api/analytics";
import type { AnalyticsData, AnalyticsDay, AnalyticsMetrics } from "../api/analytics";
import { Icon } from "../components/Icon";

const integer = new Intl.NumberFormat("ru-RU");
const decimal = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 1 });
const percent = new Intl.NumberFormat("ru-RU", { style: "percent", maximumFractionDigits: 1 });
const shortDate = new Intl.DateTimeFormat("ru-RU", { day: "numeric", month: "short", timeZone: "UTC" });
const fullDate = new Intl.DateTimeFormat("ru-RU", { day: "numeric", month: "long", timeZone: "UTC" });

const dateLabel = (value: string, format: Intl.DateTimeFormat) => format.format(new Date(value));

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

function Timeline({ values }: { values: AnalyticsDay[] }) {
  const [picked, setPicked] = useState<string | null>(null);
  const current = values.find((item) => item.day === picked)
    ?? values.slice().reverse().find((item) => item.comparisons > 0) ?? values[values.length - 1];
  const max = Math.max(1, ...values.map((item) => item.comparisons));
  return (
    <section className="analytics-card analytics-timeline" aria-label="Сравнения по дням">
      <div className="analytics-card-heading">
        <h2>Сравнения по дням</h2>
        <span className="analytics-subtle">Московское время</span>
      </div>
      <div className="analytics-chart-key">
        <span><i data-series="regular" />Без найденных расхождений</span>
        <span><i data-series="conflict" />С расхождениями</span>
      </div>
      <div className="analytics-chart-scroll">
        <div className="analytics-chart-area" style={{ minWidth: Math.max(0, values.length * 12) }}>
          <div className="analytics-chart" aria-label="Выберите день, чтобы увидеть количество сравнений">
            {values.map((item, index) => {
              const showDate = index === 0 || index === values.length - 1
                || (values.length > 7 && index % Math.ceil(values.length / 5) === 0);
              return (
                <button key={item.day} type="button" className="analytics-chart-day"
                  aria-pressed={current.day === item.day}
                  aria-label={`${dateLabel(item.day, fullDate)}, сравнений ${item.comparisons}, с расхождениями ${item.comparisons_with_conflicts}`}
                  onPointerEnter={() => setPicked(item.day)} onFocus={() => setPicked(item.day)}
                  onClick={() => setPicked(item.day)}>
                  <span className="analytics-bar" aria-hidden="true">
                    <span data-series="conflict" style={{ height: `${item.comparisons_with_conflicts / max * 100}%` }} />
                    <span data-series="regular"
                      style={{ height: `${(item.comparisons - item.comparisons_with_conflicts) / max * 100}%` }} />
                  </span>
                  {showDate && <span className="analytics-axis-label" aria-hidden="true">{dateLabel(item.day, shortDate)}</span>}
                </button>
              );
            })}
          </div>
        </div>
      </div>
      <p className="analytics-chart-detail">
        <strong>{dateLabel(current.day, fullDate)}</strong>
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
          <p className="analytics-subtle">От завершения сравнения до сохранения решения.</p>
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
      <Timeline values={data.days} />
      <div className="analytics-columns">
        <section className="analytics-card">
          <div className="analytics-card-heading"><h2>Время обработки</h2><Icon name="clock" /></div>
          <dl className="analytics-detail-list">
            <div><dt>Подготовка документа</dt>
              <dd>{averageDuration(totals.preparation_duration_ms, totals.preparations)}</dd></div>
            <div><dt>Сравнение документов</dt>
              <dd>{averageDuration(totals.comparison_duration_ms, totals.comparisons)}</dd></div>
            <div><dt>Заданий с повторной попыткой</dt><dd>{integer.format(totals.retried_jobs)}</dd></div>
            <div><dt>Заданий завершилось ошибкой</dt><dd>{integer.format(totals.failed_jobs)}</dd></div>
          </dl>
          <p className="analytics-subtle">Среднее время от постановки задания до успешного завершения.</p>
        </section>
        <ReviewBreakdown totals={totals} />
      </div>
      <section className="analytics-card">
        <div className="analytics-card-heading"><h2>Сравнения по моделям</h2></div>
        {data.models.length === 0 ? <p className="analytics-subtle">За выбранный период нет завершённых сравнений с указанной моделью.</p> : (
          <div className="analytics-table-scroll">
            <table className="analytics-table">
              <thead><tr><th>Модель</th><th>Сравнений</th><th>С расхождениями</th><th>Среднее время</th></tr></thead>
              <tbody>
                {data.models.map((row) => (
                  <tr key={row.model}>
                    <th scope="row">{row.model}</th>
                    <td>{integer.format(row.comparisons)}</td>
                    <td>{conflictRate(row.comparisons_with_conflicts, row.comparisons)}</td>
                    <td>{averageDuration(row.comparison_duration_ms, row.comparisons)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}

export function AnalyticsPanel({ projectId }: { projectId: string }) {
  const [days, setDays] = useState(30);
  const [version, setVersion] = useState(0);
  const [data, setData] = useState<AnalyticsData>();
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(6000)]);
    void getAnalytics(projectId, days, signal).then((result) => {
      if (!controller.signal.aborted) setData(result);
    }).catch(() => {
      if (!controller.signal.aborted) setFailed(true);
    });
    return () => controller.abort();
  }, [projectId, days, version]);

  function refresh() {
    setFailed(false);
    setData(undefined);
    setVersion((previous) => previous + 1);
  }

  return (
    <section className="analytics-dashboard" aria-label="Аналитика проекта">
      <div className="analytics-toolbar">
        <label className="field">
          <span>Период</span>
          <select value={days} onChange={(event) => {
            setDays(Number(event.target.value));
            setData(undefined);
            setFailed(false);
          }}>
            <option value={7}>Последние 7 дней</option>
            <option value={30}>Последние 30 дней</option>
            <option value={90}>Последние 90 дней</option>
          </select>
        </label>
        <button type="button" className="button secondary" onClick={refresh}>Обновить</button>
      </div>
      {failed && <p className="state-card error" role="alert">Аналитика временно недоступна. Попробуйте обновить данные.</p>}
      {!data && !failed && <p className="state-card" role="status">Загружаем аналитику…</p>}
      {data && (
        Object.values(data.totals).some(Boolean)
          ? <Dashboard key={days} data={data} />
          : <p className="state-card">За выбранный период событий пока нет.</p>
      )}
    </section>
  );
}
