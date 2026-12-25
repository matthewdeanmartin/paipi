import {
  HttpErrorResponse,
  HttpEvent,
  HttpHeaders,
  HttpInterceptorFn,
  HttpRequest,
  HttpResponse,
} from '@angular/common/http';
import { from, Observable } from 'rxjs';
import data from '../../demo/data.json';

/**
 * Stands in for the server on the demo site. It replays what scripts/record_demo.py
 * saved, and gets READMEs of packages on PyPI from PyPI, whose authors own them.
 */
interface Idea {
  readme: string;
  tests?: string;
  error?: string;
}
interface Recording {
  model: string;
  recorded: string;
  searches: { query: string; pages: Partial<SearchResult>[][] }[];
  ideas: Record<string, Idea>;
}
const recording = data as unknown as Recording;

export const demo: { recorded: string; queries: string[] } | null = {
  recorded: recording.recorded,
  queries: recording.searches.map((s) => s.query),
};

/** What a visitor made during this visit. Nothing is kept. */
const opened = new Set<string>();
const written = new Set<string>();
const packaged = new Set<string>();

const wait = (ms: number) => new Promise((done) => setTimeout(done, ms));
const same = (query: string) => query.trim().toLowerCase();

class Failure {
  constructor(
    readonly status: number,
    readonly detail: string,
  ) {}
}

const byModel = { 'X-PAIPI-Model-Used': recording.model };

async function search(params: HttpRequest<unknown>['params']): Promise<SearchResponse> {
  const query = params.get('q') ?? '';
  const more = params.get('more') === 'true';
  const found = query
    ? recording.searches.filter((s) => same(s.query) === same(query))
    : recording.searches;
  if (!found.length) {
    throw new Failure(
      404,
      `This demo only knows the searches on its start page. Run PAIPI yourself to search for “${query}”.`,
    );
  }
  await wait(!query ? 0 : opened.has(same(query)) && !more ? 100 : 1200);
  opened.add(same(query));
  const key = `more ${same(query)}`;
  const pages = found.flatMap((s) =>
    more ? [s.pages[1]] : opened.has(key) ? s.pages : [s.pages[0]],
  );
  if (more && opened.has(key)) throw new Failure(404, 'The demo has no more for this search.');
  if (more) opened.add(key);
  const results = pages.flat().map(
    (r) =>
      ({
        package_exists: false,
        readme_cached: false,
        package_cached: false,
        version: '',
        ...r,
      }) as SearchResult,
  );
  return { info: { query, count: results.length, model_used: recording.model }, results };
}

async function pypiReadme(name: string): Promise<HttpResponse<string>> {
  const response = await fetch(`https://pypi.org/pypi/${encodeURIComponent(name)}/json`);
  if (!response.ok) throw new Failure(502, `PyPI answered ${response.status}.`);
  const { info } = await response.json();
  const markdown = /markdown/.test(info.description_content_type ?? '');
  const body = markdown
    ? info.description
    : `This README is not Markdown, which is all that the demo can show. [Read it on PyPI](https://pypi.org/project/${name}/).`;
  return new HttpResponse({ body, headers: new HttpHeaders({ 'Content-Type': 'text/markdown' }) });
}

function idea(name: string): Idea {
  if (!Object.hasOwn(recording.ideas, name)) {
    throw new Failure(404, 'The demo has no recording of this one.');
  }
  return recording.ideas[name];
}

async function answer(request: HttpRequest<unknown>): Promise<HttpResponse<unknown>> {
  const path = request.url.replace(/^\/api\//, '').replace(/\?.*/, '');
  const body = request.body as { name?: string; metadata?: { name: string } } | null;
  const ok = (value: unknown, headers = {}) =>
    new HttpResponse({ status: 200, body: value, headers: new HttpHeaders(headers) });

  if (path === 'search') return ok(await search(request.params));
  if (path === 'search/history') {
    const items = recording.searches.map((s) => ({
      query: s.query,
      count: s.pages[0].length,
      created_at: recording.recorded,
      model: recording.model,
    }));
    return ok({ items });
  }
  if (path === 'models') {
    const models = [{ id: recording.model, name: recording.model }];
    return ok({ default: recording.model, configured: [recording.model], models });
  }
  if (path === 'availability') {
    const name = new URLSearchParams(request.url.split('?')[1]).get('name') ?? '';
    const known = Object.hasOwn(recording.ideas, name);
    return ok({
      name,
      readme_cached: known ? written.has(name) : isReal(name),
      package_cached: packaged.has(name),
      readme_model: written.has(name) ? recording.model : null,
      package_model: packaged.has(name) ? recording.model : null,
      package_tests: packaged.has(name) ? recording.ideas[name].tests : null,
    });
  }
  if (path.startsWith('readme/by-name/')) {
    const name = decodeURIComponent(path.slice('readme/by-name/'.length));
    if (written.has(name)) return ok(recording.ideas[name].readme, byModel);
    return pypiReadme(name);
  }
  if (path === 'readme') {
    const name = body?.name ?? '';
    const { readme } = idea(name);
    await wait(1500);
    written.add(name);
    return ok(readme, byModel);
  }
  if (path === 'generate_package') {
    const name = body?.metadata?.name ?? '';
    const { tests, error } = idea(name);
    await wait(packaged.has(name) ? 100 : 2500);
    if (error) throw new Failure(502, error);
    const zip = await fetch(`packages/${encodeURIComponent(name)}.zip`);
    if (!zip.ok) throw new Failure(502, 'The package could not be downloaded.');
    packaged.add(name);
    return ok(await zip.blob(), { ...byModel, 'X-PAIPI-Tests': tests ?? 'skipped' });
  }
  throw new Failure(404, 'The demo cannot do this.');
}

function isReal(name: string): boolean {
  return recording.searches.some((s) =>
    s.pages.flat().some((r) => r.name === name && r.package_exists),
  );
}

const replay: HttpInterceptorFn = (request): Observable<HttpEvent<unknown>> =>
  from(
    answer(request).catch((e: unknown) => {
      const { status, detail } =
        e instanceof Failure ? e : new Failure(0, 'The demo could not reach PyPI.');
      const json = JSON.stringify({ detail });
      // As HttpClient would: parsed only where JSON was asked for.
      const error =
        request.responseType === 'json'
          ? { detail }
          : request.responseType === 'blob'
            ? new Blob([json])
            : json;
      throw new HttpErrorResponse({ status, error, url: request.url });
    }),
  );

export const interceptors: HttpInterceptorFn[] = [replay];
