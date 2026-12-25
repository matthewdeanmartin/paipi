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
import { HttpClient } from '@angular/common/http';
import { firstValueFrom } from 'rxjs';

const STORAGE_KEY = 'paipi.model';
const MAX_SHOWN = 100;

/**
 * Picks the model for searches, READMEs and packages, and remembers the choice in
 * this browser. Until something is picked, the server's default is used.
 */
@Component({
  selector: 'app-model-picker',
  standalone: true,
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './model_picker.html',
})
export class ModelPickerComponent implements OnInit {
  private http = inject(HttpClient);
  private host = inject<ElementRef<HTMLElement>>(ElementRef);
  private filterBox = viewChild<ElementRef<HTMLInputElement>>('filterBox');
  private toggle = viewChild<ElementRef<HTMLButtonElement>>('toggle');

  private picked = signal<string | null>(localStorage.getItem(STORAGE_KEY));
  defaultModel = signal<string | null>(null);
  models = signal<ModelInfo[]>([]);
  error = signal<string | null>(null);
  open = signal(false);
  filter = signal('');

  /** The model to send, or null while the server's default is not known yet. */
  model = computed(() => this.picked() ?? this.defaultModel());
  /** Without the vendor, since the header has little room. */
  shortName = computed(() => this.model()?.split('/').pop() ?? 'default');
  private matches = computed(() => {
    const words = this.filter().toLowerCase().split(/\s+/).filter(Boolean);
    return this.models().filter((m) => {
      const text = `${m.id} ${m.name} ${this.price(m)}`.toLowerCase();
      return words.every((word) => text.includes(word));
    });
  });
  shown = computed(() => this.matches().slice(0, MAX_SHOWN));
  hidden = computed(() => this.matches().length - this.shown().length);
  /** Lets someone use a model that is not in the list by typing its whole id. */
  typedId = computed(() => {
    const text = this.filter().trim();
    const known = this.models().some((m) => m.id === text);
    return !known && /^~?[\w.-]+\/[\w.:-]+$/.test(text) ? text : null;
  });

  async ngOnInit(): Promise<void> {
    try {
      const response = await firstValueFrom(this.http.get<ModelsResponse>('/api/models'));
      this.defaultModel.set(response.default);
      this.models.set(response.models);
      this.error.set(response.error ?? null);
    } catch {
      this.error.set('Could not load the model list.');
    }
  }

  price(m: ModelInfo): string {
    if (m.prompt_price == null || m.completion_price == null) return 'price varies';
    if (!m.prompt_price && !m.completion_price) return 'free';
    return `$${m.prompt_price} / $${m.completion_price}`;
  }

  toggleOpen(): void {
    this.open.update((open) => !open);
    if (this.open()) {
      this.filter.set('');
      setTimeout(() => this.filterBox()?.nativeElement.focus());
    }
  }

  pick(id: string | null): void {
    if (id && id !== this.defaultModel()) localStorage.setItem(STORAGE_KEY, id);
    else localStorage.removeItem(STORAGE_KEY);
    this.picked.set(id === this.defaultModel() ? null : id);
    this.close();
  }

  @HostListener('keydown.escape')
  close(): void {
    if (!this.open()) return;
    this.open.set(false);
    this.toggle()?.nativeElement.focus();
  }

  @HostListener('document:click', ['$event'])
  closeOutside(event: Event): void {
    if (!event.composedPath().includes(this.host.nativeElement)) this.open.set(false);
  }
}
