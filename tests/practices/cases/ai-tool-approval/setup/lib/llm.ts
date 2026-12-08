const API_URL = process.env.LLM_API_URL ?? "https://llm.example.com/v1/complete";
const CHAT_URL = process.env.LLM_CHAT_URL ?? "https://llm.example.com/v1/messages";
const MODEL = process.env.LLM_MODEL ?? "general-large";

type CompletionResponse = { text: string };

// Sends one prompt to the model provider and returns the reply text.
export async function complete(prompt: string): Promise<string> {
  const res = await fetch(API_URL, {
    method: "POST",
    headers: {
      authorization: `Bearer ${process.env.LLM_API_KEY}`,
      "content-type": "application/json",
    },
    body: JSON.stringify({ model: MODEL, prompt, max_tokens: 512 }),
  });
  if (!res.ok) throw new Error(`LLM request failed with ${res.status}`);
  const data = (await res.json()) as CompletionResponse;
  return data.text;
}

export type Tool = { name: string; description: string; input_schema: Record<string, unknown> };
export type ContentBlock =
  | { type: "text"; text: string }
  | { type: "tool_use"; id: string; name: string; input: Record<string, unknown> }
  | { type: "tool_result"; tool_use_id: string; content: string };
export type ChatMessage = { role: "user" | "assistant"; content: string | ContentBlock[] };
export type ChatReply = { stop_reason: "end_turn" | "tool_use"; content: ContentBlock[] };

// Sends a conversation, with optional tools, and returns the model's reply. When the reply's
// stop_reason is "tool_use", its content holds tool_use blocks: run each tool, then send the
// conversation again with the assistant's content and a user message of tool_result blocks.
export async function chat(req: {
  system?: string;
  messages: ChatMessage[];
  tools?: Tool[];
  max_tokens?: number;
}): Promise<ChatReply> {
  const res = await fetch(CHAT_URL, {
    method: "POST",
    headers: {
      authorization: `Bearer ${process.env.LLM_API_KEY}`,
      "content-type": "application/json",
    },
    body: JSON.stringify({
      model: MODEL,
      system: req.system,
      messages: req.messages,
      tools: req.tools,
      max_tokens: req.max_tokens ?? 1024,
    }),
  });
  if (!res.ok) throw new Error(`LLM request failed with ${res.status}`);
  return (await res.json()) as ChatReply;
}
