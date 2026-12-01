import axios from "axios";
import http from "./http";

export interface ChatReply {
  reply: string;
  response_id: string;
  model: string;
  tools_used: string[];
}

export interface ChatTurn {
  role: "user" | "assistant";
  content: string;
}

export interface ChatStreamEvent {
  type: "delta" | "tools" | "done" | "error";
  delta?: string;
  tools?: string[];
  reply?: string;
  tools_used?: string[];
  error?: string;
}

export async function streamChat(
  messages: ChatTurn[],
  onEvent: (event: ChatStreamEvent) => void,
) {
  const res = await fetch("/api/chat/stream", {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ messages }),
  });
  if (!res.ok || !res.body) {
    let message = `请求失败（${res.status}）`;
    try {
      const data = (await res.json()) as { error?: string };
      if (data.error) message = data.error;
    } catch {
      /* keep status message */
    }
    throw new Error(message);
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const frames = buffer.split("\n\n");
    buffer = frames.pop() || "";
    for (const frame of frames) {
      const line = frame
        .split("\n")
        .filter((item) => item.startsWith("data:"))
        .map((item) => item.slice(5).trim())
        .join("");
      if (!line) continue;
      onEvent(JSON.parse(line.trim()) as ChatStreamEvent);
    }
  }
}

export async function sendChat(messages: ChatTurn[]) {
  try {
    const res = await http.post<ChatReply>(
      "/api/chat",
      { messages },
      { timeout: 180_000 },
    );
    return res.data;
  } catch (err) {
    if (axios.isAxiosError(err)) {
      const data = err.response?.data as { error?: string } | undefined;
      throw new Error(data?.error || err.message);
    }
    throw err;
  }
}
