import { Component, ElementRef, effect, inject, signal, viewChild } from '@angular/core';
import { ChatStore } from '../chat-store';

@Component({
  selector: 'app-agent',
  imports: [],
  templateUrl: './agent.html',
  styleUrl: './agent.scss',
})
export class Agent {
  store = inject(ChatStore);
  draft = signal('');
  private scroller = viewChild<ElementRef<HTMLElement>>('scroller');

  constructor() {
    // Whenever a message is added (or "Thinking…" appears), scroll to the newest one
    effect(() => {
      this.store.messages();
      this.store.busy();
      const el = this.scroller()?.nativeElement;
      if (el) setTimeout(() => (el.scrollTop = el.scrollHeight));
    });
  }

  send() {
    const text = this.draft().trim();
    if (!text || this.store.busy()) return;
    this.store.send(text);
    this.draft.set('');
  }
}