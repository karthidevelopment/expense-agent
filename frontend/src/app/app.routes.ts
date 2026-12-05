import { Routes } from '@angular/router';
import { Agent } from './agent/agent';
import { History } from './history/history';

export const routes: Routes = [
    { path: 'agent', component: Agent },
    { path: 'history', component: History },
    { path: '', redirectTo: 'agent', pathMatch: 'full' },
];