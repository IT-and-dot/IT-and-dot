export function Metrics({ items }: {
  items: { label: string; value: number }[];
}) {
  return (
    <dl className="metrics">
      {items.map(({ label, value }) => (
        <div className="metric" key={label}>
          <dt>{label}</dt>
          <dd>{value.toLocaleString("ru-RU")}</dd>
        </div>
      ))}
    </dl>
  );
}
