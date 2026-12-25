import { HttpInterceptorFn } from '@angular/common/http';

/** The normal build talks to the server. The demo build uses backend.demo.ts instead. */
export const interceptors: HttpInterceptorFn[] = [];
export const demo = null as { recorded: string; queries: string[] } | null;
