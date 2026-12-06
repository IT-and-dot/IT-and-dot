import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";

import { listDocuments, originalUrl, uploadDocument } from "../api/documents";
import type { JobStatus, ProjectDocument } from "../api/documents";
import type { Project } from "../api/projects";
import { Icon } from "../components/Icon";
import { Metrics } from "../components/Metrics";
import type { WorkspaceView } from "../pages/ProjectsPage";
import { ComparisonPanel } from "./ComparisonPanel";

const statuses: Record<JobStatus, string> = {
  queued: "В очереди",
  running: "Обрабатывается",
  succeeded: "Готов к сравнению",
  failed: "Ошибка обработки",
};

const dateFormat = new Intl.DateTimeFormat("ru-RU", { dateStyle: "medium", timeStyle: "short" });

export function DocumentRegistry({ project, view }: { project: Project; view: WorkspaceView }) {
  const projectId = project.id;
  const inputRef = useRef<HTMLInputElement>(null);
  const [documents, setDocuments] = useState<ProjectDocument[] | null>(null);
  const [loadError, setLoadError] = useState(false);
  const [revision, setRevision] = useState(0);
  const [files, setFiles] = useState<File[]>([]);
  const [uploading, setUploading] = useState(false);
  const [uploaded, setUploaded] = useState(0);
  const [dragging, setDragging] = useState(false);
  const [errors, setErrors] = useState<{ file: string; message: string }[]>([]);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");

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
  }, [projectId, revision]);

  function queueFiles(selected: File[]) {
    if (uploading || !selected.length) return;
    setFiles(selected);
    setUploaded(0);
    setErrors([]);
  }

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
    setRevision((value) => value + 1);
  }

  const ready = documents?.filter(({ status }) => status === "succeeded").length ?? 0;
  const preparing = documents?.filter(({ status }) => status === "running" || status === "queued").length ?? 0;
  const visible = documents?.filter((document) => {
    const query = search.trim().toLocaleLowerCase("ru-RU");
    const names = [document.title, document.original_filename];
    return (statusFilter === "all" || document.status === statusFilter)
      && names.some((name) => name?.toLocaleLowerCase("ru-RU").includes(query));
  });

  return (
    <>
      {view === "documents" && (
        <>
          {documents && <Metrics items={[
            { label: "Документов", value: documents.length, icon: "documents", accent: true },
            { label: "Готово к анализу", value: ready, icon: "check" },
            { label: "В обработке", value: preparing, icon: "clock" },
          ]} />}
          <section className="card upload-card" aria-labelledby="upload-title" data-dragging={dragging || undefined}
            onDragOver={(event) => {
              if (!event.dataTransfer.types.includes("Files")) return;
              event.preventDefault();
              if (!uploading) setDragging(true);
            }}
            onDragLeave={(event) => {
              if (!(event.relatedTarget instanceof Node) || !event.currentTarget.contains(event.relatedTarget)) {
                setDragging(false);
              }
            }}
            onDrop={(event) => {
              event.preventDefault();
              setDragging(false);
              queueFiles(Array.from(event.dataTransfer.files));
            }}>
            <form onSubmit={submit}>
              <div className="upload-row">
                <div className="upload-icon"><Icon name="upload" /></div>
                <div className="upload-copy">
                  <h2 id="upload-title">Загрузить документы</h2>
                  <p id="upload-formats">Перетащите PDF, DOCX, TXT или MD сюда. До 25 МиБ на файл.</p>
                  <input ref={inputRef} id="project-files" type="file" accept=".pdf,.docx,.txt,.md" multiple hidden
                    disabled={uploading} aria-label="Файлы для загрузки" aria-describedby="upload-formats"
                    onChange={(event) => queueFiles(Array.from(event.target.files ?? []))} />
                </div>
                <button type="button" className="button secondary" onClick={() => inputRef.current?.click()} disabled={uploading}>
                  Выбрать файлы
                </button>
              </div>
              {files.length > 0 && (
                <div className="pending-upload">
                  <ul aria-label="Выбранные файлы">
                    {files.map((file, index) => <li key={index}><Icon name="file" /> {file.name}</li>)}
                  </ul>
                  <button type="submit" className="button" disabled={uploading}>
                    {uploading ? "Загружаем…" : "Загрузить файлы"}
                  </button>
                </div>
              )}
            </form>
            {uploaded > 0 && <p className="feedback" role="status">Загружено файлов · {uploaded}</p>}
            {errors.length > 0 && (
              <ul className="error" role="alert">
                {errors.map(({ file, message }, index) => <li key={index}>{file} — {message}</li>)}
              </ul>
            )}
          </section>

          {documents && (
            <section className="card library" aria-labelledby="registry-title">
              <div className="section-heading">
                <h2 id="registry-title">Библиотека документов</h2>
                {ready >= 2 && <a className="button" href="#analysis">К анализу</a>}
              </div>
              {!!documents.length && (
                <div className="registry-filters">
                  <label className="field">
                    <span>Поиск по названию</span>
                    <input type="search" value={search} onChange={(event) => setSearch(event.target.value)} />
                  </label>
                  <label className="field">
                    <span>Статус</span>
                    <select value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)}>
                      <option value="all">Все статусы</option>
                      {Object.entries(statuses).map(([id, label]) => <option key={id} value={id}>{label}</option>)}
                    </select>
                  </label>
                </div>
              )}
              {documents.length === 0 && <p className="muted">Пока нет документов. Загрузите файлы для сравнения.</p>}
              {documents.length > 0 && !visible?.length && <p className="muted">По этим фильтрам ничего не найдено.</p>}
              {!!visible?.length && (
                <div className="table-scroll">
                  <table className="registry" role="table" aria-labelledby="registry-title">
                    <thead role="rowgroup">
                      <tr role="row">
                        <th scope="col" role="columnheader">Название</th>
                        <th scope="col" role="columnheader">Формат</th>
                        <th scope="col" role="columnheader">Статус</th>
                        <th scope="col" role="columnheader">Загружен</th>
                        <th scope="col" role="columnheader">Оригинал</th>
                      </tr>
                    </thead>
                    <tbody role="rowgroup">
                      {visible.map((document) => (
                        <tr key={document.id} role="row">
                          <th scope="row" role="rowheader">
                            <div className="file-name">
                              <Icon name="file" />
                              <span>{document.title ?? document.original_filename}
                                {document.title && <small>{document.original_filename}</small>}
                              </span>
                            </div>
                          </th>
                          <td role="cell"><span className="file-format">{document.file_format.toUpperCase()}</span></td>
                          <td role="cell">
                            <span className="status" data-status={document.status ?? "missing"}>
                              {document.waiting_for_model ? "Ожидает повторной попытки" : document.status ? statuses[document.status] : "Нет задания"}
                            </span>
                            {document.waiting_for_model && <small>Повторим автоматически. Файл уже сохранён.</small>}
                            {document.preparation_error && <small>{document.preparation_error}</small>}
                          </td>
                          <td role="cell"><time dateTime={document.uploaded_at}>{dateFormat.format(new Date(document.uploaded_at))}</time></td>
                          <td role="cell">
                            <a className="original-link" href={originalUrl(projectId, document.id)} download
                              aria-label={"Скачать оригинал " + document.original_filename}>
                              <Icon name="download" /> Скачать
                            </a>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          )}
        </>
      )}

      {documents === null && !loadError && <p className="state-card" role="status">Загружаем библиотеку…</p>}
      {loadError && (
        <div className="state-card">
          <p className="error" role="alert">Не удалось обновить библиотеку.</p>
          <button type="button" className="button secondary" onClick={() => setRevision((value) => value + 1)}>
            Загрузить библиотеку снова
          </button>
        </div>
      )}
      {documents && <ComparisonPanel projectId={projectId} documents={documents} view={view} />}
    </>
  );
}
