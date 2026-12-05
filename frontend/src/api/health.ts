export async function checkApi(signal: AbortSignal): Promise<boolean> {
  const response = await fetch("/api/health", { cache: "no-store", signal });
  if (!response.ok) return false;

  const body: unknown = await response.json();
  return (
    typeof body === "object" &&
    body !== null &&
    "status" in body &&
    body.status === "ok"
  );
}
