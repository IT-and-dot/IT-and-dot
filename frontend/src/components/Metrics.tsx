import { Icon } from "./Icon";
import type { IconName } from "./Icon";

export function Metrics({ items }: {
  items: { label: string; value: number; icon: IconName; accent?: boolean }[];
}) {
  return (
    <dl className="metrics">
      {items.map(({ label, value, icon, accent }) => (
        <div className="metric" key={label} data-accent={accent || undefined}>
          <div className="metric-icon"><Icon name={icon} /></div>
          <dt>{label}</dt>
          <dd>{value.toLocaleString("ru-RU")}</dd>
        </div>
      ))}
    </dl>
  );
}
