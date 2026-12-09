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

export interface PendingAction {
    tool: string;
    args: Record<string, unknown>;
    summary: string;
}

export interface ChatResponse {
    reply: string;
    pending: PendingAction | null;
}

export interface ConfirmResponse {
    result: Expense;
    history_id: number;
    reply: string;
}

export interface CreditStatus {
    start_usd: number;
    spent_usd: number;
    remaining_usd: number;
    month_messages: number;
    month_cost_usd: number;
    pause_below_usd: number;
    paused: boolean;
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

    chat(message: string) {
        return this.http.post<ChatResponse>(`${this.base}/chat`, { message });
    }

    confirm(action: PendingAction) {
        return this.http.post<ConfirmResponse>(`${this.base}/chat/confirm`, {
            tool: action.tool,
            args: action.args,
        });
    }

    getCredit() {
        return this.http.get<CreditStatus>(`${this.base}/admin/credit`);
    }
}