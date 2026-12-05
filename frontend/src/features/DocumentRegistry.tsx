import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";

import { listDocuments, originalUrl, uploadDocument } from "../api/documents";
import type { JobStatus, ProjectDocument } from "../api/documents";
import type { Project } from "../api/projects";
import { ComparisonPanel } from "./ComparisonPanel";

const statuses: Record<JobStatus, string> = {
  queued: "В очереди",
  running: "Обрабатывается",
  succeeded: "Готов к сравнению",
  failed: "Ошибка обработки",
};

const dateFormat = new Intl.DateTimeFormat("ru-RU", {
  dateStyle: "medium",
  timeStyle: "short",
});

type Props = {
  project: Project;
  revision: number;
  onRegistryChanged: () => void;
};

export function DocumentRegistry({ project, revision, onRegistryChanged }: Props) {
  const projectId = project.id;
  const inputRef = useRef<HTMLInputElement>(null);
  const [documents, setDocuments] = useState<ProjectDocument[] | null>(null);
  const [loadError, setLoadError] = useState(false);
  const [loadAttempt, setLoadAttempt] = useState(0);
  const [files, setFiles] = useState<File[]>([]);
  const [uploading, setUploading] = useState(false);
  const [uploaded, setUploaded] = useState(0);
  const [errors, setErrors] = useState<{ file: string; message: string }[]>([]);

  useEffect(() => {
    const request = new AbortController();
    let timer: number | undefined;

    async function refresh() {
      try {
        const signal = AbortSignal.any([request.signal, AbortSignal.timeout(5000)]);
        const items = await listDocuments(projectId, signal);
        if (request.signal.aborted) return;
        setLoadError(false);
        setDocuments(items);
        if (items.some(({ status }) => status === "queued" || status === "running")) {
          timer = window.setTimeout(() => void refresh(), 2500);
        }
      } catch {
        if (!request.signal.aborted) setLoadError(true);
      }
    }

    void refresh();
    return () => {
      request.abort();
      window.clearTimeout(timer);
    };
  }, [projectId, loadAttempt, revision]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (uploading || !files.length) return;
    setUploading(true);
    setUploaded(0);
    setErrors([]);
    const failures: { file: string; message: string }[] = [];
    for (const file of files) {
      try {
        await uploadDocument(projectId, file);
      } catch (error) {
        failures.push({
          file: file.name,
          message: error instanceof Error ? error.message : "Не удалось загрузить файл.",
        });
      }
    }
    setUploaded(files.length - failures.length);
    setErrors(failures);
    setFiles([]);
    setUploading(false);
    if (inputRef.current) inputRef.current.value = "";
    onRegistryChanged();
  }

  const registry = (
    <section aria-labelledby="registry-title">
      <h2 id="registry-title">Документы проекта «{project.name}»</h2>
      <form className="document-form" onSubmit={submit}>
        <div className="field">
          <label htmlFor="project-files">Файлы для загрузки</label>
          <input
            ref={inputRef}
            id="project-files"
            type="file"
            accept=".pdf,.docx,.txt"
            multiple
            disabled={uploading}
            aria-describedby="upload-formats"
            onChange={(event) => {
              setFiles(Array.from(event.target.files ?? []));
              setUploaded(0);
              setErrors([]);
            }}
          />
          <small id="upload-formats">PDF, DOCX и TXT, до 25 МиБ на файл.</small>
        </div>
        <button type="submit" disabled={uploading || files.length === 0}>
          {uploading ? "Загружаем…" : "Загрузить"}
        </button>
      </form>

      {uploaded > 0 && <p role="status">Загружено файлов: {uploaded}</p>}
      {errors.length > 0 && (
        <ul className="error" role="alert">
          {errors.map(({ file, message }, index) => (
            <li key={index}>{file} — {message}</li>
          ))}
        </ul>
      )}
      {documents === null && !loadError && <p role="status">Загружаем реестр…</p>}
      {loadError && (
        <div>
          <p className="error" role="alert">Не удалось обновить реестр.</p>
          <button type="button" onClick={() => setLoadAttempt((attempt) => attempt + 1)}>
            Загрузить реестр снова
          </button>
        </div>
      )}
      {documents?.length === 0 && <p>Пока нет документов.</p>}
      {!!documents?.length && (
        <div className="registry-scroll">
          <table className="registry">
            <thead>
              <tr>
                <th scope="col">Документ</th>
                <th scope="col">Формат</th>
                <th scope="col">Статус</th>
                <th scope="col">Загружен</th>
                <th scope="col">Оригинал</th>
              </tr>
            </thead>
            <tbody>
              {documents.map((document) => (
                <tr key={document.id}>
                  <th scope="row">
                    {document.title ?? document.original_filename}
                    {document.title && <small>{document.original_filename}</small>}
                  </th>
                  <td>{document.file_format.toUpperCase()}</td>
                  <td>
                    <span className="document-status" data-status={document.status ?? "missing"}>
                      {document.status ? statuses[document.status] : "Нет задания"}
                    </span>
                    {document.preparation_error && <small>{document.preparation_error}</small>}
                  </td>
                  <td>
                    <time dateTime={document.uploaded_at}>
                      {dateFormat.format(new Date(document.uploaded_at))}
                    </time>
                  </td>
                  <td>
                    <a
                      href={originalUrl(projectId, document.id)}
                      download
                      aria-label={"Скачать оригинал " + document.original_filename}
                    >
                      Скачать
                    </a>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
  return (
    <>
      {registry}
      {documents && <ComparisonPanel projectId={projectId} documents={documents} />}
    </>
  );
}
