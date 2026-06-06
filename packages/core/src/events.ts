export interface CoreEvents {
  "session.created": { sessionId: string; mode: "single" | "group"; agentIds: string[] };
  "message.received": { sessionId: string; messageId: string };
  "agent.started": { sessionId: string; agentId: string };
  "agent.responded": { sessionId: string; agentId: string; messageId: string };
  "plugin.loaded": { pluginId: string };
  "plugin.failed": { pluginId: string; error: Error };
}

type EventHandler<T> = (event: T) => void | Promise<void>;

export class EventBus<Events extends object = CoreEvents> {
  private readonly handlers = new Map<keyof Events, Set<EventHandler<unknown>>>();

  on<K extends keyof Events>(type: K, handler: EventHandler<Events[K]>): () => void {
    const handlers = this.handlers.get(type) ?? new Set<EventHandler<unknown>>();
    handlers.add(handler as EventHandler<unknown>);
    this.handlers.set(type, handlers);
    return () => handlers.delete(handler as EventHandler<unknown>);
  }

  async emit<K extends keyof Events>(type: K, event: Events[K]): Promise<void> {
    const handlers = this.handlers.get(type);
    if (!handlers) return;
    await Promise.all([...handlers].map((handler) => handler(event)));
  }
}
