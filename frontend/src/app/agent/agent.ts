import { Component, inject, signal } from '@angular/core';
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

  send() {
    const text = this.draft().trim();
    if (!text || this.store.busy()) return;
    this.store.send(text);
    this.draft.set('');
  }
}