export type Project = {
  id: string;
  name: string;
  created_at: string;
};

const endpoint = "/api/projects";

export async function listProjects(signal: AbortSignal, archived = false): Promise<Project[]> {
  const response = await fetch(archived ? endpoint + "?archived=true" : endpoint, { signal, cache: "no-store" });
  if (!response.ok) throw new Error("Не удалось загрузить проекты");
  return response.json();
}

export async function createProject(name: string): Promise<Project> {
  const response = await fetch(endpoint, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name }),
  });
  if (!response.ok) throw new Error("Не удалось создать проект");
  return response.json();
}

export async function setProjectArchived(id: string, archived: boolean): Promise<Project> {
  const response = await fetch(endpoint + "/" + encodeURIComponent(id), {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ archived }),
  });
  if (!response.ok) throw new Error("Не удалось изменить состояние проекта");
  return response.json();
}
