import benchmark from "../data/model-benchmark.json";
import "./ModelBenchmark.css";

const percentage = new Intl.NumberFormat("ru-RU", { style: "percent", maximumFractionDigits: 1 });

function duration(seconds: number) {
  const total = Math.round(seconds);
  return total < 60 ? `${total} с` : `${Math.floor(total / 60)} мин ${total % 60} с`;
}

export function ModelBenchmark() {
  return (
    <section className="analytics-card benchmark" aria-labelledby="benchmark-title">
      <h2 id="benchmark-title">Сравнение моделей</h2>
      <p className="analytics-subtle benchmark-source" id="benchmark-source">Эксперт кейса предоставил 8 документов. Команда вручную разметила в них {benchmark.expected} расхождений для проверки моделей.</p>
      <div className="analytics-table-scroll" tabIndex={0} role="region" aria-labelledby="benchmark-title">
        <table className="analytics-table" aria-labelledby="benchmark-title" aria-describedby="benchmark-source">
          <thead><tr>
            <th scope="col">Модель</th><th scope="col">Найдено из {benchmark.expected}</th>
            <th scope="col">Ложные тревоги</th><th scope="col" title="Доля верных среди найденных расхождений">Точность (Precision)</th>
            <th scope="col" title="Доля найденных среди размеченных расхождений">Полнота (Recall)</th>
            <th scope="col" title="Среднее гармоническое точности и полноты">F1</th><th scope="col">Время</th>
          </tr></thead>
          <tbody>{benchmark.models.map(row => {
            const reported = row.matched + row.falseAlarms;
            const f1Denominator = reported + benchmark.expected;
            return <tr key={row.model}>
              <th scope="row">{row.model}</th><td>{row.matched}</td><td>{row.falseAlarms}</td>
              <td>{reported ? percentage.format(row.matched / reported) : "—"}</td>
              <td>{benchmark.expected ? percentage.format(row.matched / benchmark.expected) : "—"}</td>
              <td>{f1Denominator ? percentage.format(2 * row.matched / f1Denominator) : "—"}</td><td>{duration(row.seconds)}</td>
            </tr>;
          })}</tbody>
        </table>
      </div>
    </section>
  );
}
