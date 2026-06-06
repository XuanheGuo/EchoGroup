import { z } from "zod";
import type { LlmProvider, LlmRequest } from "./contracts.ts";

const responseSchema = z.object({
  choices: z.array(z.object({ message: z.object({ content: z.string().nullable() }) })).min(1),
});

export interface OpenAICompatibleOptions {
  baseUrl: string;
  apiKey: string;
  model: string;
  timeoutMs?: number;
}

export class OpenAICompatibleProvider implements LlmProvider {
  readonly id = "openai-compatible";

  constructor(private readonly options: OpenAICompatibleOptions) {}

  async complete(request: LlmRequest): Promise<string> {
    if (!this.options.apiKey) throw new Error("LLM API key is not configured. Set LLM_API_KEY in .env");
    let lastError: Error | undefined;
    for (let attempt = 0; attempt < 3; attempt += 1) {
      try {
        return await this.requestCompletion(request);
      } catch (error) {
        lastError = error instanceof Error ? error : new Error(String(error));
        if (request.signal?.aborted || !/\b(429|500|502|503|504)\b/.test(lastError.message) || attempt === 2)
          throw lastError;
        await sleep(300 * 2 ** attempt, request.signal);
      }
    }
    throw lastError ?? new Error("LLM request failed");
  }

  async *stream(request: LlmRequest): AsyncIterable<string> {
    if (!this.options.apiKey) throw new Error("LLM API key is not configured. Set LLM_API_KEY in .env");
    const timeout = AbortSignal.timeout(this.options.timeoutMs ?? 90_000);
    const signal = request.signal ? AbortSignal.any([request.signal, timeout]) : timeout;
    const response = await fetch(`${this.options.baseUrl.replace(/\/$/, "")}/chat/completions`, {
      method: "POST",
      headers: { "content-type": "application/json", authorization: `Bearer ${this.options.apiKey}` },
      body: JSON.stringify({
        model: this.options.model,
        messages: request.messages,
        temperature: request.temperature ?? 0.7,
        stream: true,
      }),
      signal,
    });
    if (!response.ok) throw new Error(`LLM request failed (${response.status}): ${await response.text()}`);
    if (!response.body) throw new Error("LLM streaming response has no body");
    const decoder = new TextDecoder();
    let buffer = "";
    for await (const chunk of response.body) {
      buffer += decoder.decode(chunk, { stream: true });
      const lines = buffer.split("\n");
      buffer = lines.pop() ?? "";
      for (const line of lines) {
        const data = line.trim().replace(/^data:\s*/, "");
        if (!data || data === "[DONE]") continue;
        try {
          const parsed = JSON.parse(data) as { choices?: Array<{ delta?: { content?: string } }> };
          const content = parsed.choices?.[0]?.delta?.content;
          if (content) yield content;
        } catch {
          /* ignore keepalive */
        }
      }
    }
  }

  private async requestCompletion(request: LlmRequest): Promise<string> {
    const timeout = AbortSignal.timeout(this.options.timeoutMs ?? 90_000);
    const signal = request.signal ? AbortSignal.any([request.signal, timeout]) : timeout;
    const response = await fetch(`${this.options.baseUrl.replace(/\/$/, "")}/chat/completions`, {
      method: "POST",
      headers: { "content-type": "application/json", authorization: `Bearer ${this.options.apiKey}` },
      body: JSON.stringify({
        model: this.options.model,
        messages: request.messages,
        temperature: request.temperature ?? 0.7,
      }),
      signal,
    });
    if (!response.ok) throw new Error(`LLM request failed (${response.status}): ${await response.text()}`);
    const parsed = responseSchema.parse(await response.json());
    return parsed.choices[0]?.message.content?.trim() ?? "";
  }
}

async function sleep(milliseconds: number, signal?: AbortSignal): Promise<void> {
  await new Promise<void>((resolve, reject) => {
    const timer = setTimeout(resolve, milliseconds);
    signal?.addEventListener(
      "abort",
      () => {
        clearTimeout(timer);
        reject(signal.reason);
      },
      { once: true },
    );
  });
}
