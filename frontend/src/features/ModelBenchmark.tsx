import { useState } from "react";

import benchmark from "../data/model-benchmark.json";
import "./ModelBenchmark.css";

const percentage = new Intl.NumberFormat("ru-RU", { style: "percent", maximumFractionDigits: 1 });
const date = new Intl.DateTimeFormat("ru-RU", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });
const versions = ["v3", "v2"] as const;

function duration(seconds: number) {
  const total = Math.round(seconds);
  return total < 60 ? `${total} с` : `${Math.floor(total / 60)} мин ${total % 60} с`;
}

export function ModelBenchmark() {
  const [version, setVersion] = useState<(typeof versions)[number]>("v3");
  const rows = benchmark.versions[version];
  const control = rows.filter(row => row.syntheticCorrect !== null);

  return (
    <section className="analytics-card benchmark" aria-labelledby="benchmark-title">
      <div className="benchmark-heading">
        <div>
          <p className="benchmark-overline">Контрольный набор · {date.format(new Date(benchmark.testedOn))}</p>
          <h2 id="benchmark-title">Качество моделей</h2>
        </div>
        <div className="benchmark-switch" role="group" aria-label="Версия промпта">
          <span>Промпт</span>
          {versions.map(v => (
            <button type="button" key={v} aria-pressed={version === v} onClick={() => setVersion(v)}>{v}</button>
          ))}
        </div>
      </div>
      <p className="benchmark-intro">Команда вручную разметила <strong>{benchmark.expected} расхождений</strong> в {benchmark.documents} документах.
        {" "}Каждая модель сравнивала ранее извлечённые ею требования. Результаты контрольных прогонов общие для всех проектов.</p>

      <div className="analytics-table-scroll benchmark-scroll" role="region" aria-label="Результаты моделей на контрольном наборе" tabIndex={0}>
        <table className="analytics-table benchmark-table">
          <caption className="benchmark-sr">Результаты по ручной разметке, промпт {version}</caption>
          <thead><tr>
            <th scope="col">Модель</th><th scope="col">Найдено из {benchmark.expected}</th>
            <th scope="col">Ложные тревоги</th><th scope="col">Точность</th>
            <th scope="col">Нужно проверить</th><th scope="col">Время сравнения</th>
          </tr></thead>
          <tbody>{rows.map(row => (
            <tr key={row.model}>
              <th scope="row">{row.model}</th>
              <td><div className="benchmark-found"><strong>{row.matched} из {benchmark.expected}</strong>
                <span aria-hidden="true"><i style={{width: `${100 * row.matched / benchmark.expected}%`}} /></span>
              </div></td>
              <td>{row.falseAlarms}</td>
              <td>{row.matched + row.falseAlarms === 0 ? "—" : percentage.format(row.matched / (row.matched + row.falseAlarms))}</td>
              <td>{row.review}</td><td>{duration(row.seconds)}</td>
            </tr>
          ))}</tbody>
        </table>
      </div>

      {version === "v3" && <p className="benchmark-takeaway">
        YandexGPT и DeepSeek нашли все 20 расхождений. YandexGPT завершил сравнение быстрее всех,
        а у DeepSeek не было ложных тревог. У Qwen четыре пропуска связаны с пустым результатом извлечения из одного документа.
      </p>}
      <p className="benchmark-note">Точность — доля подтверждённых разметкой расхождений среди всех, о которых сообщила модель.
        Карточки «Нужно проверить» учитываются отдельно. Время указано для одного прогона без подготовки файлов.</p>

      <details className="benchmark-control" key={version}>
        <summary>Двуязычный тест</summary>
        {control.length > 0 ? <>
          <p className="benchmark-note">Отдельная проверка на новых русских и английских цитатах. Из 36 возможных пар у четырёх заранее задан ожидаемый результат. Остальные 32 следовало пропустить.</p>
          <div className="analytics-table-scroll benchmark-scroll" role="region" aria-label="Результаты двуязычного теста" tabIndex={0}>
            <table className="analytics-table benchmark-table">
              <caption className="benchmark-sr">Двуязычный тест, промпт {version}</caption>
              <thead><tr><th scope="col">Модель</th><th scope="col">Верный исход из 4</th><th scope="col">Лишние пары</th></tr></thead>
              <tbody>{control.map(row => <tr key={row.model}><th scope="row">{row.model}</th>
                <td>{row.syntheticCorrect} из 4</td><td>{row.syntheticExtra}</td></tr>)}</tbody>
            </table>
          </div>
        </> : <p className="benchmark-note">Для этой версии промпта двуязычный тест не проводился.</p>}
      </details>
    </section>
  );
}
