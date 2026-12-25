import {
  ChangeDetectionStrategy,
  Component,
  computed,
  EventEmitter,
  inject,
  Input,
  OnInit,
  Output,
  signal
} from '@angular/core';
import { HttpClient, HttpErrorResponse } from '@angular/common/http';
import { marked } from 'marked';
import { firstValueFrom } from 'rxjs';

@Component({
  selector: 'app-package-detail',
  standalone: true,
  imports: [],
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './package_page.html',
})
// Implement the OnInit interface
export class PackageDetailComponent implements OnInit {
  @Input({ required: true }) package!: SearchResult;
  /** The picked model, or null for the server's default. */
  @Input() model: string | null = null;
  @Input() backLink = '/';
  @Input() query = '';
  @Output() back = new EventEmitter<Event>();

  @Output() readmeGenerated = new EventEmitter<string>();

  private http = inject(HttpClient);
  private readonly apiUrl = '/api';

  readmeContent = signal<string | null>(null);
  /** The README is HTML already, since it was not Markdown. */
  private readmeIsHtml = signal(false);
  readmeIsLoading = signal<boolean>(false);
  packageIsLoading = signal<boolean>(false);
  readmeError = signal<string | null>(null);
  readmeModel = signal<string | null>(null);
  packageModel = signal<string | null>(null);
  packageTests = signal<string | null>(null);
  copied = signal(false);
  readonly testNames: Record<string, string> = {
    passed: 'its own tests pass',
    failed: 'its own tests fail',
    skipped: 'not run, needs Docker',
  };
  packageError = signal<string | null>(null);
  /** Set by Regenerate, so the next README and package do not come from the cache. */
  private regenerate = false;
  private rebuild = false;

  /**
   * A README comes from a stranger on PyPI or from a model, so it is not trusted.
   * Angular removes scripts from what is bound to innerHTML.
   */
  readmeHtml = computed<string | null>(() => {
    const markdown = this.readmeContent();
    if (!markdown || this.readmeIsHtml()) return markdown;
    return marked.parse(markdown, { async: false });
  });

  private options(): Record<string, string> {
    return this.model ? { model: this.model } : {};
  }


  ngOnInit(): void {
    this.checkAndLoadCachedReadme();
  }

  async checkAndLoadCachedReadme(): Promise<void> {
    this.readmeIsLoading.set(true);
    this.readmeError.set(null);
    this.readmeContent.set(null);

    try {
      const availabilityUrl = `${this.apiUrl}/availability?name=${encodeURIComponent(this.package.name)}`;
      const availability = await firstValueFrom(this.http.get<AvailabilityResponse>(availabilityUrl));
      this.readmeModel.set(availability.readme_model ?? this.package.readme_model ?? null);
      this.packageModel.set(availability.package_model ?? this.package.package_model ?? null);

      this.packageTests.set(availability.package_tests ?? null);

      if (availability.readme_cached) {
        const readmeUrl = `${this.apiUrl}/readme/by-name/${encodeURIComponent(this.package.name)}?render_rst=true`;
        const response = await firstValueFrom(this.http.get(readmeUrl, { responseType: 'text', observe: 'response' }));
        this.readmeIsHtml.set((response.headers.get('Content-Type') ?? '').startsWith('text/html'));
        this.readmeContent.set(response.body ?? '');
        this.readmeModel.set(response.headers.get('X-PAIPI-Model-Used') ?? this.readmeModel());
      } else {
      }
    } catch (err: any) {
      console.error("Failed to check/load cached README:", err);
      this.readmeError.set(err.error?.detail || err.message || 'Could not check for cached README.');
    } finally {
      this.readmeIsLoading.set(false);
    }
  }

  async onGenerateReadme(): Promise<void> {

    this.readmeIsLoading.set(true);
    this.readmeError.set(null);
    this.readmeContent.set(null);

    const payload: ReadmeRequest = {
      name: this.package.name,
      summary: this.package.summary,
      description: this.package.description,
      license: this.package.license,
      homepage: this.package.home_page,
      documentation_url: this.package.project_urls?.['Documentation'],
      python_requires: this.package.requires_python,
    };

    try {
      const response = await firstValueFrom(
        this.http.post(`${this.apiUrl}/readme`, payload, {
          responseType: 'text',
          observe: 'response',
          params: { ...this.options(), refresh: this.regenerate },
        })
      );
      this.readmeIsHtml.set(false);
      this.readmeContent.set(response.body ?? '');
      this.readmeModel.set(response.headers.get('X-PAIPI-Model-Used'));
      // A package made from an earlier README no longer fits.
      this.rebuild = true;
      this.regenerate = false;


      this.readmeGenerated.emit(this.package.name);

    } catch (err: any) {
      console.error("README Generation Error:", err);
      this.readmeError.set(await this.errorText(err, 'Failed to generate README.'));
    } finally {
      this.readmeIsLoading.set(false);
    }
  }

  async onDownloadPackage(): Promise<void> {
    const markdown = this.readmeContent();
    if (!markdown) return;

    this.packageIsLoading.set(true);
    this.packageError.set(null);
    const payload: PackageGenerateRequest = {
      readme_markdown: markdown,
      metadata: { ...this.package }
    };

    try {
      const response = await firstValueFrom(
        this.http.post(`${this.apiUrl}/generate_package`, payload, {
          responseType: 'blob',
          observe: 'response',
          params: { ...this.options(), refresh: this.rebuild },
        })
      );
      const blob = response.body;
      if (!blob) {
        throw new Error('The server returned an empty package archive.');
      }
      this.packageModel.set(response.headers.get('X-PAIPI-Model-Used'));
      this.packageTests.set(response.headers.get('X-PAIPI-Tests'));
      this.rebuild = false;
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `${this.package.name.replace(/[^a-z0-9]/gi, '_')}.zip`;
      document.body.appendChild(a);
      a.click();
      window.URL.revokeObjectURL(url);
      a.remove();
    } catch (err) {
      console.error("Package Download Error:", err);
      this.packageError.set(await this.errorText(err, 'Could not generate the package.'));
    } finally {
      this.packageIsLoading.set(false);
    }
  }

  /** The body of a failed text or file request is not parsed, so do that here. */
  private async errorText(err: unknown, fallback: string): Promise<string> {
    if (!(err instanceof HttpErrorResponse)) return fallback;
    try {
      const body = err.error instanceof Blob ? await err.error.text() : err.error;
      const detail = JSON.parse(body).detail;
      if (typeof detail === 'string') return detail;
    } catch {
      // Not JSON.
    }
    return fallback;
  }

  async onRegenerate(): Promise<void> {
    this.regenerate = true;
    this.packageError.set(null);
    await this.onGenerateReadme();
  }

  get installCommand(): string {
    return `uv add ${this.package.name}`;
  }

  async copyInstall(): Promise<void> {
    await navigator.clipboard.writeText(this.installCommand);
    this.copied.set(true);
    setTimeout(() => this.copied.set(false), 2000);
  }

  /** Some packages put the whole license text here. */
  get shortLicense(): string {
    return (this.package.license ?? '').trim().split('\n')[0].slice(0, 60);
  }

  get links(): { name: string; url: string }[] {
    const urls = { PyPI: this.package.package_url, ...this.package.project_urls };
    return Object.entries(urls).flatMap(([name, url]) => (url ? [{ name, url }] : []));
  }

  /**
   * Utility to split keywords for display.
   */
  splitKeywords(keywords: string | null | undefined): string[] {
    if (!keywords) return [];
    return keywords.split(/, | |,\s*/).map(k => k.trim()).filter(Boolean);
  }
}
