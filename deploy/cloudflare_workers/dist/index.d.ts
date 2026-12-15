declare const _default: {
    scheduled(event: ScheduledEvent, env: Env, ctx: ExecutionContext): Promise<void>;
    fetch(request: Request, env: Env, ctx: ExecutionContext): Promise<Response>;
};
export default _default;
interface Env {
    RESULTS: KVNamespace;
}
interface ScheduledEvent {
    cron: string;
    scheduledTime: number;
}
interface ExecutionContext {
    waitUntil(promise: Promise<any>): void;
    passThroughOnException(): void;
}
interface KVNamespace {
    put(key: string, value: string): Promise<void>;
    get(key: string): Promise<string | null>;
    delete(key: string): Promise<void>;
}
//# sourceMappingURL=index.d.ts.map