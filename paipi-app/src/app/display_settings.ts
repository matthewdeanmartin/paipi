import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  HostListener,
  inject,
  signal,
  viewChild,
} from '@angular/core';

/**
 * Light or dark, and the accent color. index.html applies the saved choice before the
 * page is drawn, so the names of the keys and attributes are there as well.
 */
@Component({
  selector: 'app-display-settings',
  standalone: true,
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './display_settings.html',
})
export class DisplaySettingsComponent {
  private host = inject<ElementRef<HTMLElement>>(ElementRef);
  private toggle = viewChild<ElementRef<HTMLButtonElement>>('toggle');
  private root = document.documentElement;

  readonly modes = [
    { id: 'system', name: 'System' },
    { id: 'light', name: 'Light' },
    { id: 'dark', name: 'Dark' },
  ];
  readonly colors = [
    { id: 'blue', name: 'PyPI blue', swatch: '#006dad' },
    { id: 'green', name: 'Green', swatch: '#216e1f' },
    { id: 'red', name: 'Red', swatch: '#b21d38' },
    { id: 'violet', name: 'Violet', swatch: '#783cb9' },
    { id: 'rust', name: 'Rust', swatch: '#a72f10' },
    { id: 'grey', name: 'Greyscale', swatch: '#555555' },
  ];
  mode = signal(this.root.dataset['mode'] ?? 'system');
  color = signal(this.root.dataset['color'] ?? 'blue');
  open = signal(false);

  setMode(id: string): void {
    this.mode.set(id);
    this.save('mode', id, 'system');
  }

  setColor(id: string): void {
    this.color.set(id);
    this.save('color', id, 'blue');
  }

  private save(key: 'mode' | 'color', value: string, fallback: string): void {
    if (value === fallback) {
      delete this.root.dataset[key];
      localStorage.removeItem(`paipi.${key}`);
    } else {
      this.root.dataset[key] = value;
      localStorage.setItem(`paipi.${key}`, value);
    }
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
