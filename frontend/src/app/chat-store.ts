import { Service, inject, signal } from '@angular/core';
import { HttpErrorResponse } from '@angular/common/http';
import { ExpenseApi, PendingAction } from './expense-api';

export interface ChatMessage {
    from: 'user' | 'agent';
    text: string;
    pending?: PendingAction;               // set when the agent asks for confirmation
    status?: 'waiting' | 'saved' | 'cancelled';
}

/** Holds the conversation, so it survives switching tabs. */
@Service()
export class ChatStore {
    private api = inject(ExpenseApi);

    messages = signal<ChatMessage[]>([
        { from: 'agent', text: 'Hi! Tell me what you spent, fix an entry, or ask about your spending.' },
    ]);
    busy = signal(false);

    send(text: string) {
        this.add({ from: 'user', text });
        this.busy.set(true);
        this.api.chat(text).subscribe({
            next: (res) => {
                this.add(
                    res.pending
                        ? { from: 'agent', text: res.reply, pending: res.pending, status: 'waiting' }
                        : { from: 'agent', text: res.reply },
                );
                this.busy.set(false);
            },
            error: (err: HttpErrorResponse) => {
                this.add({ from: 'agent', text: this.errorText(err) });
                this.busy.set(false);
            },
        });
    }

    confirm(index: number) {
        const msg = this.messages()[index];
        if (!msg.pending || msg.status !== 'waiting') return;
        this.busy.set(true);
        this.api.confirm(msg.pending).subscribe({
            next: (res) => {
                this.setStatus(index, 'saved');
                this.add({ from: 'agent', text: res.reply });
                this.busy.set(false);
            },
            error: (err: HttpErrorResponse) => {
                this.add({ from: 'agent', text: this.errorText(err) });
                this.busy.set(false);
            },
        });
    }

    cancel(index: number) {
        this.setStatus(index, 'cancelled');
        this.add({ from: 'agent', text: 'Okay, nothing was changed.' });
    }

    private add(message: ChatMessage) {
        this.messages.update((list) => [...list, message]);
    }

    private setStatus(index: number, status: ChatMessage['status']) {
        this.messages.update((list) => list.map((m, i) => (i === index ? { ...m, status } : m)));
    }

    private errorText(err: HttpErrorResponse): string {
        if (err.status === 0) return 'Cannot reach the server. Is the backend running?';
        return err.error?.detail ?? 'Something went wrong. Please try again.';
    }
}