import { Component, inject, signal } from '@angular/core';
import { HttpErrorResponse } from '@angular/common/http';
import { Router } from '@angular/router';
import { Auth } from '../auth';

@Component({
  selector: 'app-login',
  imports: [],
  templateUrl: './login.html',
  styleUrl: './login.scss',
})
export class Login {
  private auth = inject(Auth);
  private router = inject(Router);

  mode = signal<'login' | 'signup'>('login');
  email = signal('');
  password = signal('');
  name = signal('');
  invite = signal('');
  error = signal('');
  busy = signal(false);

  switchMode() {
    this.mode.set(this.mode() === 'login' ? 'signup' : 'login');
    this.error.set('');
  }

  async submit() {
    this.error.set('');
    this.busy.set(true);
    try {
      if (this.mode() === 'login') {
        await this.auth.login(this.email(), this.password());
      } else {
        await this.auth.register(this.email(), this.password(), this.name(), this.invite());
      }
      this.password.set('');
      await this.router.navigateByUrl('/agent');
    } catch (err) {
      const e = err as HttpErrorResponse;
      this.error.set(e.status === 0 ? 'Cannot reach the server.' : (e.error?.detail ?? 'Something went wrong.'));
    } finally {
      this.busy.set(false);
    }
  }
}