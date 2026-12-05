import { Service, inject } from '@angular/core';
import { HttpClient } from '@angular/common/http';

export interface Expense {
    id: number;
    amount: number;
    category: string;
    note: string;
    spent_on: string;
}

export interface Summary {
    month: string;
    total: number;
    by_category: Record<string, number>;
}

@Service()
export class ExpenseApi {
    private http = inject(HttpClient);
    private base = '/api';

    listExpenses(month: string) {
        return this.http.get<Expense[]>(`${this.base}/expenses`, { params: { month } });
    }

    getSummary(month: string) {
        return this.http.get<Summary>(`${this.base}/summary`, { params: { month } });
    }
}