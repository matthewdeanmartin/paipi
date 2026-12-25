import {
  ChangeDetectionStrategy,
  Component,
  computed,
  ElementRef,
  HostListener,
  inject,
  OnInit,
  signal,
  viewChild,
} from '@angular/core';
import { FormsModule } from '@angular/forms';
import { HttpClient, HttpErrorResponse } from '@angular/common/http';
import { firstValueFrom } from 'rxjs';
import { demo } from './backend';
import { DisplaySettingsComponent } from './display_settings';
import { ModelPickerComponent } from './model_picker';
import { PackageDetailComponent } from './package_page';

type Filter = 'all' | 'real' | 'ideas';
/** What the address says: a search, the model that did it, and an open package. */
interface Place {
  q?: string;
  model?: string | null;
  package?: string;
}

/**
 * The page. The address decides what it shows, so Back, reload and links to a search
 * or package work. They cost nothing, since the server remembers the results.
 */
@Component({
  selector: 'app-root',
  standalone: true,
  imports: [
    FormsModule,
    DisplaySettingsComponent,
    ModelPickerComponent,
    PackageDetailComponent,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './app.html',
})
export class App implements OnInit {
  private http = inject(HttpClient);
  private readonly apiUrl = '/api';
  private searchBox = viewChild<ElementRef<HTMLInputElement>>('searchBox');
  private picker = viewChild.required(ModelPickerComponent);
  /** Answers to an older search are dropped. */
  private searches = 0;

  readonly demo = demo;
  readonly examples = demo?.queries ?? [
    'parse fixed width cobol files',
    'terminal markdown viewer',
    'pdf tables',
  ];
  query = signal('');
  place = signal<Place>({});
  results = signal<SearchResult[]>([]);
  searchModel = signal<string | null>(null);
  modelsTried = signal<string[]>([]);
  loading = signal(false);
  loadingMore = signal(false);
  error = signal<string | null>(null);
  history = signal<SearchHistoryItem[]>([]);
  filter = signal<Filter>('all');

  pickedModel = computed(() => this.picker().model());
  searched = computed(() => this.place().q !== undefined);
  filters = computed(() => {
    const all = this.results().length;
    const real = this.results().filter((r) => r.package_exists).length;
    return [
      { id: 'all' as Filter, name: 'All', count: all },
      { id: 'real' as Filter, name: 'On PyPI', count: real },
      { id: 'ideas' as Filter, name: 'Ideas', count: all - real },
    ];
  });
  shown = computed(() =>
    this.results().filter(
      (r) => this.filter() === 'all' || r.package_exists === (this.filter() === 'real'),
    ),
  );
  selected = computed(() => {
    const name = this.place().package;
    return name ? (this.results().find((r) => r.name === name) ?? null) : null;
  });

  ngOnInit(): void {
    void this.loadHistory();
    this.showAddress();
  }

  link(place: Place): string {
    const params = new URLSearchParams();
    if (place.q !== undefined) params.set('q', place.q);
    if (place.model) params.set('model', place.model);
    if (place.package) params.set('package', place.package);
    const text = params.toString();
    // Relative to <base href>, since the demo is not at the root of its site.
    return text ? `?${text}` : './';
  }

  packageLink(pkg: SearchResult): Place {
    return { ...this.place(), package: pkg.name };
  }

  /** Follows a link inside the page, unless it is meant for another tab. */
  go(event: Event, place: Place): void {
    if (event instanceof MouseEvent && (event.ctrlKey || event.metaKey || event.shiftKey)) return;
    event.preventDefault();
    history.pushState(null, '', this.link(place));
    this.showAddress();
    window.scrollTo(0, 0);
  }

  @HostListener('window:popstate')
  showAddress(): void {
    const params = new URLSearchParams(location.search);
    const before = this.place();
    const place: Place = {
      q: params.get('q') ?? undefined,
      model: params.get('model'),
      package: params.get('package') ?? undefined,
    };
    this.place.set(place);
    document.title = [place.package ?? place.q, 'PAIPI'].filter(Boolean).join(' · ');
    this.query.set(place.q ?? '');
    if (place.q === undefined) {
      this.searches++;
      this.results.set([]);
      this.error.set(null);
      this.loading.set(false);
      void this.loadHistory();
    } else if (place.q !== before.q || place.model !== before.model) {
      void this.search();
    }
  }

  @HostListener('document:keydown', ['$event'])
  focusSearch(event: Event): void {
    const target = event.target as HTMLElement;
    if ((event as KeyboardEvent).key !== '/' || target.closest('input, textarea, select')) return;
    event.preventDefault();
    this.searchBox()?.nativeElement.focus();
  }

  onSearch(event: Event): void {
    const place = { q: this.query().trim(), model: this.pickedModel() };
    const same = this.link(place) === this.link(this.place());
    this.go(event, place);
    // The address did not change, but someone who presses Search wants a search.
    if (same && this.error()) void this.search();
  }

  /** Asks the picked model again, since it has other ideas every time. */
  onSearchAgain(): void {
    const place = { q: this.place().q, model: this.pickedModel() };
    history.replaceState(null, '', this.link(place));
    this.place.set(place);
    void this.search(true);
  }

  async onMore(): Promise<void> {
    const search = this.searches;
    this.loadingMore.set(true);
    this.error.set(null);
    try {
      const response = await this.fetchResults({ more: true });
      if (search === this.searches) this.results.update((r) => [...r, ...response.results]);
    } catch (e) {
      if (search === this.searches) this.error.set(this.errorText(e));
    } finally {
      this.loadingMore.set(false);
    }
  }

  onReadmeGenerated(name: string): void {
    this.results.update((results) =>
      results.map((r) => (r.name === name ? { ...r, readme_cached: true } : r)),
    );
  }

  private async search(refresh = false): Promise<void> {
    const search = ++this.searches;
    this.loading.set(true);
    this.error.set(null);
    this.results.set([]);
    this.filter.set('all');
    try {
      const response = await this.fetchResults({ refresh });
      if (search !== this.searches) return;
      this.results.set(response.results);
      this.searchModel.set(response.info.model_used ?? null);
      this.modelsTried.set(response.info.models_tried ?? []);
    } catch (e) {
      if (search === this.searches) this.error.set(this.errorText(e));
    } finally {
      if (search === this.searches) this.loading.set(false);
    }
  }

  private fetchResults(options: Record<string, boolean>): Promise<SearchResponse> {
    const { q, model } = this.place();
    const params: Record<string, string | boolean> = { q: q ?? '', ...options };
    if (model) params['model'] = model;
    return firstValueFrom(this.http.get<SearchResponse>(`${this.apiUrl}/search`, { params }));
  }

  private async loadHistory(): Promise<void> {
    try {
      const response = await firstValueFrom(
        this.http.get<{ items: SearchHistoryItem[] }>(`${this.apiUrl}/search/history`),
      );
      this.history.set(response.items.filter((item) => item.count > 0).slice(0, 15));
    } catch {
      // Only a convenience, so the page works without it.
    }
  }

  private errorText(error: unknown): string {
    if (!(error instanceof HttpErrorResponse)) return 'The search failed.';
    const detail = error.error?.detail;
    if (typeof detail === 'string') return detail;
    return error.status ? `The server answered ${error.status}.` : 'The server did not answer.';
  }
}
