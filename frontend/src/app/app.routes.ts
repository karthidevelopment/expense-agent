import { Routes } from '@angular/router';
import { Agent } from './agent/agent';
import { authGuard } from './auth-guard';
import { History } from './history/history';
import { Login } from './login/login';

export const routes: Routes = [
    { path: 'login', component: Login },
    { path: 'agent', component: Agent, canActivate: [authGuard] },
    { path: 'history', component: History, canActivate: [authGuard] },
    { path: '', redirectTo: 'agent', pathMatch: 'full' },
];