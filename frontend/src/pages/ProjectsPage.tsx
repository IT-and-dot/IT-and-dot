import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";

import { createProject, listProjects, setProjectArchived } from "../api/projects";
import type { Project } from "../api/projects";
import logo from "../assets/t1.png";
import { Icon } from "../components/Icon";
import { AnalyticsPanel } from "../features/AnalyticsPanel";
import { DocumentRegistry } from "../features/DocumentRegistry";

const views = {
  documents: { label: "Документы", title: "Документы проекта", icon: "documents" },
  analysis: { label: "Анализ", title: "Анализ документов", icon: "analysis" },
  results: { label: "Результаты", title: "Результаты сравнения", icon: "results" },
  analytics: { label: "Статистика", title: "Статистика проекта", icon: "chart" },
} as const;

type PageView = keyof typeof views;
export type WorkspaceView = Exclude<PageView, "analytics">;

function getView(): PageView {
  const hash = window.location.hash;
  if (hash === "#analysis") return "analysis";
  if (hash === "#results") return "results";
  if (hash === "#analytics") return "analytics";
  return "documents";
}

function selectProject(id: string | null) {
  const url = new URL(window.location.href);
  if (id === null) url.searchParams.delete("project");
  else url.searchParams.set("project", id);
  window.history.replaceState(null, "", url);
}

export function ProjectsPage() {
  const [view, setView] = useState(getView);
  const [projects, setProjects] = useState<Project[] | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [loadError, setLoadError] = useState(false);
  const [loadAttempt, setLoadAttempt] = useState(0);
  const [name, setName] = useState("");
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState(false);
  const dialog = useRef<HTMLDialogElement>(null);
  const archiveDialog = useRef<HTMLDialogElement>(null);
  const archiveRequest = useRef<AbortController | null>(null);
  const [archivedProjects, setArchivedProjects] = useState<Project[] | null>(null);
  const [archiveError, setArchiveError] = useState("");
  const [archiveStatus, setArchiveStatus] = useState("");
  const [confirmArchive, setConfirmArchive] = useState(false);
  const [updatingArchive, setUpdatingArchive] = useState(false);

  useEffect(() => {
    const updateView = () => setView(getView());
    window.addEventListener("hashchange", updateView);
    return () => window.removeEventListener("hashchange", updateView);
  }, []);

  useEffect(() => {
    const request = new AbortController();
    const signal = AbortSignal.any([request.signal, AbortSignal.timeout(5000)]);
    void listProjects(signal)
      .then((items) => {
        if (request.signal.aborted) return;
        const fromUrl = new URLSearchParams(window.location.search).get("project");
        const selected = items.find((item) => item.id === fromUrl) ?? items[0];
        setProjects(items);
        setSelectedId(selected?.id ?? null);
        if (fromUrl && fromUrl !== selected?.id) selectProject(selected?.id ?? null);
      })
      .catch(() => {
        if (!request.signal.aborted) setLoadError(true);
      });
    return () => request.abort();
  }, [loadAttempt]);

  const active = projects?.find((project) => project.id === selectedId);

  function choose(id: string | null) {
    setSelectedId(id);
    selectProject(id);
  }

  function showProjectForm() {
    setSaveError(false);
    dialog.current?.showModal();
  }

  async function loadArchive() {
    archiveRequest.current?.abort();
    const request = new AbortController();
    archiveRequest.current = request;
    setArchivedProjects(null);
    setArchiveError("");
    try {
      const items = await listProjects(AbortSignal.any([request.signal, AbortSignal.timeout(5000)]), true);
      if (!request.signal.aborted) setArchivedProjects(items);
    } catch {
      if (!request.signal.aborted) setArchiveError("Не удалось загрузить архив.");
    }
  }

  function showArchive() {
    setConfirmArchive(false);
    setArchiveStatus("");
    void loadArchive();
    archiveDialog.current?.showModal();
  }

  async function updateArchive(project: Project, archived: boolean) {
    if (updatingArchive || projects === null || archivedProjects === null) return;
    setUpdatingArchive(true);
    setArchiveError("");
    setArchiveStatus("");
    try {
      const updated = await setProjectArchived(project.id, archived);
      if (archived) {
        const remaining = projects.filter(({ id }) => id !== project.id);
        setProjects(remaining);
        if (project.id === selectedId) choose(remaining[0]?.id ?? null);
        setArchivedProjects([updated, ...archivedProjects]);
        setArchiveStatus("Проект перемещён в архив.");
      } else {
        setProjects([updated, ...projects]);
        setArchivedProjects(archivedProjects.filter(({ id }) => id !== project.id));
        if (!active) choose(updated.id);
        setArchiveStatus("Проект восстановлен.");
      }
      setConfirmArchive(false);
    } catch {
      setArchiveError(archived ? "Не удалось архивировать проект." : "Не удалось восстановить проект.");
    } finally {
      setUpdatingArchive(false);
    }
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmed = name.trim();
    if (!trimmed || saving || projects === null) return;
    setSaving(true);
    setSaveError(false);
    try {
      const project = await createProject(trimmed);
      setProjects((items) => [project, ...(items ?? [])]);
      choose(project.id);
      window.location.hash = "documents";
      setName("");
      dialog.current?.close();
    } catch {
      setSaveError(true);
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="workspace">
      <header className="workspace-header">
        <div className="workspace-bar">
          <a className="brand" href="#documents">
            <img src={logo} alt="Т1" width="540" height="224" />
            <span>Сборщик правок</span>
          </a>
          <nav className="workspace-nav" aria-label="Разделы проекта">
            {Object.entries(views).map(([id, tab]) => (
              <a key={id} href={"#" + id} aria-current={view === id ? "page" : undefined}>
                <Icon name={tab.icon} /> {tab.label}
              </a>
            ))}
          </nav>
        </div>
      </header>

      <main>
        <header className="page-heading">
          <div className="heading-art" aria-hidden="true"><span /><span /><span /></div>
          <div className="heading-copy">
            {active && <p className="heading-project">{active.name}</p>}
            <h1>{views[view].title}</h1>
          </div>
        </header>
        <div className="project-switch">
          <label className="field">
            <span>Текущий проект</span>
            <span className="select-field">
              <Icon name="folder" />
              <select id="active-project" value={selectedId ?? ""} disabled={!projects?.length}
                onChange={(event) => choose(event.target.value)}>
                {!projects?.length && <option value="">Выберите проект</option>}
                {projects?.map((project) => (
                  <option key={project.id} value={project.id}>{project.name}</option>
                ))}
              </select>
            </span>
          </label>
          {projects?.length ? (
            <button type="button" className="button secondary" onClick={showProjectForm}>
              <Icon name="plus" /> Новый проект
            </button>
          ) : null}
          {projects !== null && (
            <button type="button" className="button secondary project-archive-button" onClick={showArchive}>
              Архив проектов
            </button>
          )}
        </div>
        {projects === null && !loadError && <p className="state-card" role="status">Загружаем проекты…</p>}
        {loadError && (
          <div className="state-card">
            <p className="error" role="alert">Не удалось загрузить проекты.</p>
            <button type="button" className="button secondary" onClick={() => {
              setLoadError(false);
              setLoadAttempt((attempt) => attempt + 1);
            }}>
              Проверить снова
            </button>
          </div>
        )}
        {projects?.length === 0 && (
          <div className="state-card">
            <p>Создайте проект, чтобы собрать комплект документов для сравнения.</p>
            <button type="button" className="button" onClick={showProjectForm}>
              <Icon name="plus" /> Создать проект
            </button>
          </div>
        )}
        {active && (view === "analytics"
          ? <AnalyticsPanel key={active.id} projectId={active.id} />
          : <DocumentRegistry key={active.id} project={active} view={view} />)}
      </main>

      <dialog ref={dialog} className="project-dialog" aria-labelledby="create-title"
        onCancel={(event) => { if (saving) event.preventDefault(); }}>
        <div className="dialog-heading">
          <h2 id="create-title">Новый проект</h2>
          <button type="button" className="button icon-button secondary" aria-label="Закрыть"
            disabled={saving} onClick={() => dialog.current?.close()}><Icon name="close" /></button>
        </div>
        <form className="project-form" onSubmit={submit}>
          <div className="field">
            <label htmlFor="project-name">Название</label>
            <input id="project-name" required autoFocus value={name}
              onChange={(event) => setName(event.target.value)} />
          </div>
          {saveError && <p className="error" role="alert">Не удалось создать проект.</p>}
          <button type="submit" className="button" disabled={saving || !name.trim()}>
            {saving ? "Создаём…" : "Создать проект"}
          </button>
        </form>
      </dialog>

      <dialog ref={archiveDialog} className="project-dialog" aria-labelledby="archive-title"
        onCancel={(event) => { if (updatingArchive) event.preventDefault(); }}
        onClose={() => archiveRequest.current?.abort()}>
        <div className="dialog-heading">
          <h2 id="archive-title">Архив проектов</h2>
          <button type="button" className="button icon-button secondary" aria-label="Закрыть"
            disabled={updatingArchive} onClick={() => archiveDialog.current?.close()}><Icon name="close" /></button>
        </div>
        {active && <div className="project-archive-current">
          {confirmArchive ? <>
            <p>Архивировать проект «{active.name}»? Его можно восстановить вместе с документами и результатами.</p>
            <div className="project-archive-actions">
              <button type="button" className="button" disabled={updatingArchive}
                onClick={() => void updateArchive(active, true)}>Архивировать</button>
              <button type="button" className="button secondary" disabled={updatingArchive}
                onClick={() => setConfirmArchive(false)}>Отмена</button>
            </div>
          </> : <button type="button" className="button secondary" disabled={archivedProjects === null || updatingArchive}
            onClick={() => { setConfirmArchive(true); setArchiveStatus(""); }}>
            Архивировать текущий проект
          </button>}
        </div>}
        {archiveStatus && <p role="status">{archiveStatus}</p>}
        {archiveError && <p className="error" role="alert">{archiveError}</p>}
        {archivedProjects === null && (archiveError
          ? <button type="button" className="button secondary" onClick={() => void loadArchive()}>Загрузить снова</button>
          : <p role="status">Загружаем архив…</p>)}
        {archivedProjects?.length === 0 && <p className="muted">В архиве пока нет проектов.</p>}
        {!!archivedProjects?.length && <ul className="project-archive-list" aria-label="Архивные проекты">
          {archivedProjects.map((project) => <li key={project.id}>
            <span>{project.name}</span>
            <button type="button" className="button secondary" disabled={updatingArchive}
              aria-label={`Восстановить проект «${project.name}»`} onClick={() => void updateArchive(project, false)}>
              Восстановить
            </button>
          </li>)}
        </ul>}
      </dialog>
    </div>
  );
}
