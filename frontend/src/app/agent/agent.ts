import { Component, signal } from '@angular/core';

interface ChatMessage {
  from: 'user' | 'agent';
  text: string;
}

@Component({
  selector: 'app-agent',
  imports: [],
  templateUrl: './agent.html',
  styleUrl: './agent.scss',
})
export class Agent {
  messages = signal<ChatMessage[]>([
    { from: 'agent', text: 'Hi! Tell me what you spent, or ask about your spending.' },
  ]);
  draft = signal('');

  send() {
    const text = this.draft().trim();
    if (!text) return;
    this.messages.update((list) => [
      ...list,
      { from: 'user', text },
      { from: 'agent', text: `You said: "${text}". (The AI connects in Step 4.)` },
    ]);
    this.draft.set('');
  }
}