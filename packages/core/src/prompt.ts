import type { ChatMessage, Persona } from "./domain.ts";

export interface PromptContextRequest {
  persona: Persona;
  messages: ChatMessage[];
  userRequest: string;
}
export interface PromptContextBlock {
  id: string;
  title: string;
  content: string;
  priority: number;
  maxCharacters?: number;
}
export interface PromptContextProvider {
  provide(request: PromptContextRequest): Promise<PromptContextBlock | undefined>;
}

export class PromptContextRegistry {
  private readonly providers = new Map<string, PromptContextProvider>();
  register(id: string, provider: PromptContextProvider): () => void {
    if (this.providers.has(id)) throw new Error(`Prompt context ${id} already registered`);
    this.providers.set(id, provider);
    return () => this.providers.delete(id);
  }
  async build(request: PromptContextRequest, maxCharacters = 6_000): Promise<string> {
    const blocks = (
      await Promise.all([...this.providers.values()].map((provider) => provider.provide(request)))
    )
      .filter((item): item is PromptContextBlock => Boolean(item))
      .sort((a, b) => b.priority - a.priority);
    let used = 0;
    const output: string[] = [];
    for (const block of blocks) {
      const content = block.content.slice(0, block.maxCharacters ?? block.content.length);
      if (!content || used + content.length > maxCharacters) continue;
      output.push(`## ${block.title}\n${content}`);
      used += content.length;
    }
    return output.join("\n\n");
  }
}
