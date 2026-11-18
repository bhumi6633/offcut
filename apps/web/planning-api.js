export async function apiJSON(url, { method = "GET", data, signal } = {}) {
  const response = await fetch(url, {
    method, signal,
    headers: data === undefined ? undefined : { "Content-Type": "application/json" },
    body: data === undefined ? undefined : JSON.stringify(data),
  });
  const payload = await response.json();
  if (!response.ok) {
    const error = new Error(payload.message ?? payload.issues?.[0]?.message ?? "The planning API is unavailable.");
    error.code = payload.code;
    error.status = response.status;
    throw error;
  }
  return payload;
}
