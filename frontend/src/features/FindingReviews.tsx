import { useId, useState } from "react";
import type { FormEvent } from "react";

import { createReview } from "../api/comparisons";
import type { Finding, FindingReview, ReviewDecision } from "../api/comparisons";

const decisionLabels: Record<ReviewDecision, string> = {
  accepted: "Принято",
  rejected: "Отклонено",
  edited: "Согласовано с правкой",
};

const dateFormat = new Intl.DateTimeFormat("ru-RU", { dateStyle: "medium", timeStyle: "short" });

export function canReview(finding: Finding): boolean {
  return finding.outcome === "conflict" || finding.requires_expert || !!finding.proposed_change?.trim();
}

type ReviewFormProps = {
  projectId: string;
  comparisonId: string;
  finding: Finding;
  onSaved: (review: FindingReview) => void;
  onReload: () => void;
};

export function FindingReviewForm({ projectId, comparisonId, finding, onSaved, onReload }: ReviewFormProps) {
  const titleId = useId();
  const proposal = finding.proposed_change?.trim() || null;
  const latest = finding.reviews.at(-1);
  const [open, setOpen] = useState(false);
  const [decision, setDecision] = useState<ReviewDecision>(proposal ? "accepted" : "edited");
  const [text, setText] = useState(latest?.edited_proposal ?? proposal ?? "");
  const [comment, setComment] = useState("");
  const [saving, setSaving] = useState(false);
  const [feedback, setFeedback] = useState<{ error: boolean; message: string } | null>(null);
  const hasText = !!text.trim();
  const quotes = finding.evidence.filter((source) => "quote" in source);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (saving || (decision === "edited" && !hasText)) return;
    setSaving(true);
    setFeedback(null);
    try {
      const review = await createReview(projectId, comparisonId, finding.id, {
        decision,
        edited_proposal: decision === "edited" ? text.trim() : null,
        comment: comment.trim() || null,
        previous_review_id: latest?.id ?? null,
      });
      setComment("");
      setOpen(false);
      setFeedback({ error: false, message: "Решение сохранено в журнале." });
      onSaved(review);
    } catch (error) {
      setFeedback({
        error: true,
        message: error instanceof Error ? error.message : "Не удалось сохранить решение.",
      });
      onReload();
    } finally {
      setSaving(false);
    }
  }

  return (
    <section className="finding-explanation expert-note" aria-labelledby={titleId}>
      <div className="section-heading">
        <h3 id={titleId}>Экспертная проверка</h3>
        <div className="review-toolbar">
          <span className="status" data-status={latest?.decision ?? "missing"}>
            {latest ? decisionLabels[latest.decision] : "Ожидает решения"}
          </span>
          <button type="button" className={open ? "button secondary" : "button"} disabled={saving}
            aria-expanded={open} aria-controls={titleId + "-form"} onClick={() => setOpen(!open)}>
            {open ? "Свернуть" : latest ? "Новое решение" : "Принять решение"}
          </button>
        </div>
      </div>
      {latest && (latest.edited_proposal || latest.comment) && (
        <div className="latest-review">
          {latest.edited_proposal && <p className="review-text"><strong>Согласованная формулировка.</strong> {latest.edited_proposal}</p>}
          {latest.comment && <p className="review-text"><strong>Комментарий.</strong> {latest.comment}</p>}
        </div>
      )}

      <form className="review-form" id={titleId + "-form"} onSubmit={submit} hidden={!open}>
        <fieldset disabled={saving}>
          <label className="field">
            <span>Решение эксперта</span>
            <select value={decision} onChange={(event) => {
              setDecision(event.target.value as ReviewDecision);
              setFeedback(null);
            }}>
              {proposal && <option value="accepted">Принять предложение</option>}
              <option value="edited">Согласовать свою формулировку</option>
              <option value="rejected">Отклонить находку</option>
            </select>
          </label>
          {decision === "edited" && (
            <>
              <label className="field">
                <span>Согласованная формулировка</span>
                <textarea rows={3} value={text} required maxLength={4000}
                  onChange={(event) => setText(event.target.value)} />
              </label>
              {quotes.length > 0 && (
                <div className="review-actions">
                  {quotes.map(({ position, quote }) => (
                    <button className="button secondary" type="button" key={position} onClick={() => setText(quote)}>
                      Вставить цитату {position}
                    </button>
                  ))}
                </div>
              )}
            </>
          )}
          <label className="field">
            <span>Комментарий (необязательно)</span>
            <textarea rows={2} value={comment} maxLength={4000}
              onChange={(event) => setComment(event.target.value)} />
          </label>
          <button className="button" type="submit" disabled={decision === "edited" && !hasText}>
            {saving ? "Сохраняем…" : latest ? "Сохранить новое решение" : "Сохранить решение"}
          </button>
        </fieldset>
      </form>
      {feedback && (
        <p className={feedback.error ? "error" : "feedback"} role={feedback.error ? "alert" : "status"}>
          {feedback.message}
        </p>
      )}
    </section>
  );
}

export function ReviewJournal({ findings, describe }: {
  findings: Finding[];
  describe: (finding: Finding) => string;
}) {
  const reviews = findings.flatMap((finding) => finding.reviews.map((review) => ({ finding, review })));
  reviews.sort((a, b) => BigInt(a.review.id) < BigInt(b.review.id) ? 1 : -1);

  return (
    <section className="card" aria-labelledby="review-journal-title">
      <div className="section-heading">
        <h2 id="review-journal-title">Журнал решений</h2>
      </div>
      {reviews.length ? (
        <div className="table-scroll">
          <table className="registry review-journal" role="table" aria-labelledby="review-journal-title">
            <thead role="rowgroup">
              <tr role="row">
                <th scope="col" role="columnheader">Находка</th>
                <th scope="col" role="columnheader">Решение</th>
                <th scope="col" role="columnheader">Формулировка и комментарий</th>
                <th scope="col" role="columnheader">Время</th>
              </tr>
            </thead>
            <tbody role="rowgroup">
              {reviews.map(({ finding, review }) => {
                const wording = review.edited_proposal ?? (review.decision === "accepted" ? finding.proposed_change : null);
                return (
                  <tr key={review.id} role="row">
                    <th scope="row" role="rowheader">
                      {describe(finding)}
                      <small>{finding.evidence.map(({ document }) => document.name).join(" · ")}</small>
                    </th>
                    <td role="cell"><span className="status" data-status={review.decision}>{decisionLabels[review.decision]}</span></td>
                    <td role="cell">
                      {wording && <p className="review-text">{wording}</p>}
                      {review.comment && <p className="review-text muted">{review.comment}</p>}
                      {!wording && !review.comment && <span className="muted">—</span>}
                    </td>
                    <td role="cell"><time dateTime={review.created_at}>{dateFormat.format(new Date(review.created_at))}</time></td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : <p className="muted">Пока нет решений по этому сравнению.</p>}
    </section>
  );
}
