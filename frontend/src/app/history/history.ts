import { Component, computed, inject, signal } from '@angular/core';
import { CurrencyPipe, DatePipe } from '@angular/common';
import { CreditStatus, Expense, ExpenseApi, Summary } from '../expense-api'
import { Auth } from '../auth';

@Component({
  selector: 'app-history',
  imports: [CurrencyPipe, DatePipe],
  templateUrl: './history.html',
  styleUrl: './history.scss',
})
export class History {
  private api = inject(ExpenseApi);
  auth = inject(Auth);

  month = signal(new Date().toISOString().slice(0, 7));   // e.g. "2026-12"
  expenses = signal<Expense[]>([]);
  summary = signal<Summary | null>(null);
  credit = signal<CreditStatus | null>(null);
  error = signal('');

  categories = computed(() =>
    Object.entries(this.summary()?.by_category ?? {}).map(([name, total]) => ({ name, total }))
  );

  constructor() {
    this.load();
  }

  load() {
    this.error.set('');
    if (this.auth.user()?.is_admin) {
      this.api.getCredit().subscribe({ next: (c) => this.credit.set(c) });
    }
    this.api.getSummary(this.month()).subscribe({
      next: (s) => this.summary.set(s),
      error: () => this.error.set('Cannot reach the API. Is the backend running?'),
    });
    this.api.listExpenses(this.month()).subscribe({
      next: (list) => this.expenses.set(list),
    });
  }

  changeMonth(value: string) {
    this.month.set(value);
    this.load();
  }
}