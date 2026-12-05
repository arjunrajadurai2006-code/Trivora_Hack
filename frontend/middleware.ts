import { NextResponse, type NextRequest } from 'next/server';
import { canAccessRoute, type AppRole } from '@/lib/auth/rbac';

const PUBLIC_PAGES = ['/login', '/forgot-password', '/reset-password'];
const AUTH_CALLBACK_PREFIX = '/auth/callback';

function isPublicPath(pathname: string): boolean {
  return (
    PUBLIC_PAGES.includes(pathname) ||
    pathname.startsWith(AUTH_CALLBACK_PREFIX)
  );
}

function hasSessionCookie(request: NextRequest): boolean {
  const all = request.cookies.getAll();
  return all.some(
    (c) =>
      c.name === 'echo_session' ||
      (c.name.startsWith('sb-') && c.name.includes('-auth-token'))
  );
}

export async function middleware(request: NextRequest) {
  const { pathname, search } = request.nextUrl;

  // Never intercept /api/* — next.config.js rewrites forward them directly to FastAPI
  if (pathname.startsWith('/api/')) {
    return NextResponse.next();
  }

  const hasCookie = hasSessionCookie(request);

  if (!hasCookie) {
    if (isPublicPath(pathname)) {
      return NextResponse.next();
    }
    const loginUrl = new URL('/login', request.url);
    const target = `${pathname}${search}`;
    if (target && target !== '/') {
      loginUrl.searchParams.set('redirectTo', target);
    }
    return NextResponse.redirect(loginUrl);
  }

  // Verify session and role with FastAPI backend when accessing protected routes
  const backendBase = (process.env.BACKEND_API_URL || 'http://127.0.0.1:8000').replace(/\/$/, '');
  const cookieHeader = request.headers.get('cookie') || '';

  try {
    const res = await fetch(`${backendBase}/api/auth/session`, {
      method: 'GET',
      headers: { cookie: cookieHeader },
      cache: 'no-store',
    });

    if (!res.ok) {
      if (isPublicPath(pathname)) {
        return NextResponse.next();
      }
      const loginUrl = new URL('/login', request.url);
      loginUrl.searchParams.set('reason', res.status === 403 ? 'account_inactive' : 'session_expired');
      return NextResponse.redirect(loginUrl);
    }

    const data = await res.json();
    const role = data?.user?.role as AppRole | undefined;

    if (pathname === '/login' || pathname === '/forgot-password') {
      return NextResponse.redirect(new URL('/', request.url));
    }

    if (role && !isPublicPath(pathname) && pathname !== '/unauthorized') {
      if (!canAccessRoute(role, pathname)) {
        const deniedUrl = new URL('/unauthorized', request.url);
        deniedUrl.searchParams.set('from', pathname);
        return NextResponse.redirect(deniedUrl);
      }
    }
  } catch {
    // If backend is temporarily unreachable during initial boot, let client AuthProvider handle gracefully
    if (!isPublicPath(pathname)) {
      return NextResponse.next();
    }
  }

  return NextResponse.next();
}

export const config = {
  matcher: [
    '/((?!_next/static|_next/image|favicon.ico|.*\\.(?:svg|png|jpg|jpeg|gif|webp)$).*)',
  ],
};
