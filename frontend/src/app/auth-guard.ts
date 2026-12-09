import { inject } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';
import { Auth } from './auth';

/** Pages with this guard need a logged-in user; otherwise go to /login. */
export const authGuard: CanActivateFn = async () => {
    const auth = inject(Auth);
    const router = inject(Router);
    return (await auth.load()) ? true : router.createUrlTree(['/login']);
};