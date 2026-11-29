export interface SseFrame {
  event: string;
  data: Record<string, unknown>;
  receivedAt: string;
}

export async function streamAgentRun(params: {
  baseUrl: string;
  message: string;
  threadId: string;
  userId: string;
  maxBudgetUsd: number;
  simulateFailure?: string;
  extraBody?: Record<string, unknown>;
  signal?: AbortSignal;
  onFrame: (frame: SseFrame) => void;
}): Promise<void> {
  const cleanBase = params.baseUrl.replace(/\/+$/, "");
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
  };
  if (params.simulateFailure) {
    headers["X-Simulate-Provider-Failure"] = params.simulateFailure;
  }

  const response = await fetch(`${cleanBase}/agent/run`, {
    method: "POST",
    headers,
    signal: params.signal,
    body: JSON.stringify({
      message: params.message,
      thread_id: params.threadId,
      user_id: params.userId,
      max_budget_usd: params.maxBudgetUsd,
      ...(params.extraBody || {}),
    }),
  });

  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    try {
      const errJson = (await response.json()) as { detail?: string };
      if (errJson.detail) detail = errJson.detail;
    } catch {
      // ignore parse failure
    }
    throw new Error(detail);
  }

  if (!response.body) {
    throw new Error("Response stream body is empty.");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let currentEvent = "message";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    const lines = buffer.split(/\r?\n/);
    buffer = lines.pop() ?? "";

    for (const line of lines) {
      if (line.startsWith("event:")) {
        currentEvent = line.slice(6).trim();
      } else if (line.startsWith("data:")) {
        const raw = line.slice(5).trim();
        if (!raw) continue;
        try {
          const parsed = JSON.parse(raw) as Record<string, unknown>;
          params.onFrame({
            event: currentEvent,
            data: parsed,
            receivedAt: new Date().toLocaleTimeString(),
          });
        } catch {
          params.onFrame({
            event: currentEvent,
            data: { raw },
            receivedAt: new Date().toLocaleTimeString(),
          });
        }
      } else if (line.trim() === "") {
        currentEvent = "message";
      }
    }
  }
}
