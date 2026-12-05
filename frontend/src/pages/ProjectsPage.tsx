import { useEffect, useState } from "react";
import type { FormEvent } from "react";

import { createProject, listProjects } from "../api/projects";
import type { Project } from "../api/projects";
import { DocumentRegistry } from "../features/DocumentRegistry";

function selectProject(id: string) {
  const url = new URL(window.location.href);
  url.searchParams.set("project", id);
  window.history.replaceState(null, "", url);
}

export function ProjectsPage() {
  const [projects, setProjects] = useState<Project[] | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [loadError, setLoadError] = useState(false);
  const [loadAttempt, setLoadAttempt] = useState(0);
  const [name, setName] = useState("");
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState(false);
  const [registryRevision, setRegistryRevision] = useState(0);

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
      })
      .catch(() => {
        if (!request.signal.aborted) setLoadError(true);
      });
    return () => request.abort();
  }, [loadAttempt]);

  const active = projects?.find((project) => project.id === selectedId);

  function choose(id: string) {
    setSelectedId(id);
    selectProject(id);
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
      setName("");
    } catch {
      setSaveError(true);
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="workspace">
      <aside className="sidebar">
        <p className="brand">Сборщик правок</p>
        <label htmlFor="active-project">Текущий проект</label>
        <select
          id="active-project"
          value={selectedId ?? ""}
          disabled={!projects?.length}
          onChange={(event) => choose(event.target.value)}
        >
          {!projects?.length && <option value="">Выберите проект</option>}
          {projects?.map((project) => (
            <option key={project.id} value={project.id}>{project.name}</option>
          ))}
        </select>
      </aside>

      <main>
        <h1>Проекты</h1>
        <section aria-labelledby="create-title">
          <h2 id="create-title">Новый проект</h2>
          <form className="project-form" onSubmit={submit}>
            <div className="field">
              <label htmlFor="project-name">Название</label>
              <input
                id="project-name"
                required
                value={name}
                onChange={(event) => setName(event.target.value)}
              />
            </div>
            <button type="submit" disabled={saving || projects === null || !name.trim()}>
              {saving ? "Создаём…" : "Создать проект"}
            </button>
          </form>
          {saveError && <p className="error" role="alert">Не удалось создать проект.</p>}
        </section>

        {projects === null && !loadError && <p role="status">Загружаем проекты…</p>}
        {loadError && (
          <div className="load-error">
            <p className="error" role="alert">Не удалось загрузить проекты.</p>
            <button type="button" onClick={() => {
              setLoadError(false);
              setLoadAttempt((attempt) => attempt + 1);
            }}>
              Проверить снова
            </button>
          </div>
        )}
        {active && (
          <DocumentRegistry
            key={active.id}
            project={active}
            revision={registryRevision}
            onRegistryChanged={() => setRegistryRevision((revision) => revision + 1)}
          />
        )}
      </main>
    </div>
  );
}
