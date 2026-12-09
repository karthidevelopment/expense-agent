import { Service, inject, signal } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { firstValueFrom } from 'rxjs';

export interface User {
    id: number;
    email: string;
    name: string;
    is_admin: boolean;
}

/** Who is logged in. The session itself lives in an HttpOnly cookie that this
 *  code can't read — the browser sends it automatically with every /api request. */
@Service()
export class Auth {
    private http = inject(HttpClient);
    user = signal<User | null>(null);
    private checked = false;

    /** Ask the server once: "who am I?" (a valid cookie = logged in). */
    async load(): Promise<User | null> {
        if (!this.checked) {
            try {
                this.user.set(await firstValueFrom(this.http.get<User>('/api/auth/me')));
            } catch {
                this.user.set(null);
            }
            this.checked = true;
        }
        return this.user();
    }

    async login(email: string, password: string) {
        this.user.set(await firstValueFrom(this.http.post<User>('/api/auth/login', { email, password })));
        this.checked = true;
    }

    async register(email: string, password: string, name: string, inviteCode: string) {
        this.user.set(
            await firstValueFrom(
                this.http.post<User>('/api/auth/register', { email, password, name, invite_code: inviteCode }),
            ),
        );
        this.checked = true;
    }

    /** Mark as logged out (used when the server says 401). */
    clear() {
        this.user.set(null);
        this.checked = true;
    }

    async logout() {
        try {
            await firstValueFrom(this.http.post('/api/auth/logout', {}));
        } finally {
            // A full page load wipes everything kept in memory (like the chat),
            // so the next person on this phone sees nothing of yours.
            location.assign('/login');
        }
    }
}