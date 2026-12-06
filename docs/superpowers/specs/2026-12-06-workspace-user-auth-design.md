# Capstone Workspace Ownership & User Authentication Design

## 1. Goal & Scope

Add multi-user authentication, personal private workspaces, and team shared workspaces with role-based access control (`owner` / `editor` / `viewer`) to Capstone while maintaining 100% backward compatibility with existing `open` and `operator` deployments and strictly additive dual-lane PostgreSQL compatibility (`deploy/canary_compatibility_guard.py`).

Out of scope for this phase:
- `data-gateway` authentication or gateway-side multi-tenancy (`data-gateway` manages its own repository independently).
- Intranet SSO/OIDC live identity-provider wiring (only the `IdentityProvider` + `ProxyHeaderIdentityProvider` boundary is defined and unit-tested here).
- Automatic deployment to `local-demo` or `192.168.72.66` (`dky3-*`).

---

## 2. Authentication Modes (`CAPSTONE_AUTH_MODE`)

| Mode | Trigger | Request Credentials Accepted | Unauthenticated UI |
| --- | --- | --- | --- |
| `open` | `CAPSTONE_AUTH_MODE=open` (or unset + `CAPSTONE_THREAD_OPEN_ACCESS=true`) | None (open workspace) or `Authorization: Bearer <operator_token>` | Enters workspace directly (unchanged) |
| `operator` | `CAPSTONE_AUTH_MODE=operator` (or unset + `CAPSTONE_THREAD_OPEN_ACCESS=false`) | `Authorization: Bearer <operator_token>` (or `public_demo` token on case routes) | `TokenPrompt` (unchanged) |
| `account` | `CAPSTONE_AUTH_MODE=account` | `Cookie: capstone_session=<token>` (`HttpOnly; SameSite=Lax`), configured `ProxyHeaderIdentityProvider` (when enabled), or `Authorization: Bearer <operator_token>` | `AuthGate` (first-run admin bootstrap or username/password login + reserved SSO slot) |

- **Public endpoints** exempt from auth: `/health/ready`, `/api/v1/deployment-version`, `/api/v1/runtime-capacity`, `/api/v1/thread-access`, `/api/v1/workbench-preparation`, `/api/v1/auth/bootstrap`, `/api/v1/auth/login`, `/api/v1/auth/logout`, `/api/v1/auth/me`.
- **`/api/v1/thread-access` (`capstone-thread-access/1`) additive fields**:
  - Preserves existing `schema`, `mode` (`'open' | 'operator' | 'account'`), `execution_lane`, `companion_lanes`, `default_workspace`, `capacity`.
  - Adds:
    - `authenticated: bool`
    - `bootstrap_required: bool` (true in `account` mode when zero accounts exist in `capstone_accounts`)
    - `auth_providers: list[str]` (e.g. `["local"]` or `["local", "proxy_header"]`)
    - `user: dict | None` (`user_id`, `username`, `display_name`, `role`, `personal_workspace`, `default_workspace`)

---

## 3. PostgreSQL Schema (Strictly Additive & Canary-Safe)

> **Critical legacy table constraint**: Production and `local-dev` databases already contain a legacy table `capstone_users(user_id text PRIMARY KEY, created_at timestamptz NOT NULL DEFAULT now())` referenced by `capstone_threads(user_id)`. New account authentication uses dedicated tables `capstone_accounts` and `capstone_account_sessions` so legacy `capstone_users` rows and foreign keys stay untouched.

### 3.1 `capstone_accounts` & `capstone_account_sessions`

```sql
CREATE TABLE IF NOT EXISTS capstone_accounts (
    user_id text PRIMARY KEY,
    username text NOT NULL UNIQUE,
    display_name text NOT NULL,
    role text NOT NULL DEFAULT 'member', -- 'admin' | 'member'
    password_hash text NOT NULL DEFAULT '',
    auth_provider text NOT NULL DEFAULT 'local', -- 'local' | 'proxy_header'
    external_subject text,
    disabled boolean NOT NULL DEFAULT false,
    default_workspace text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS capstone_accounts_provider_subject_idx
    ON capstone_accounts (auth_provider, external_subject)
    WHERE external_subject IS NOT NULL;

CREATE TABLE IF NOT EXISTS capstone_account_sessions (
    token_hash text PRIMARY KEY,
    user_id text NOT NULL REFERENCES capstone_accounts(user_id) ON DELETE CASCADE,
    expires_at timestamptz NOT NULL,
    revoked boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now(),
    last_seen_at timestamptz NOT NULL DEFAULT now(),
    user_agent text NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS capstone_account_sessions_user_idx
    ON capstone_account_sessions (user_id, revoked, expires_at);
```

### 3.2 `capstone_workspaces` & `capstone_workspace_members`

```sql
ALTER TABLE capstone_workspaces ADD COLUMN IF NOT EXISTS visibility text DEFAULT 'shared';
ALTER TABLE capstone_workspaces ADD COLUMN IF NOT EXISTS owner_user_id text;
ALTER TABLE capstone_workspaces ADD COLUMN IF NOT EXISTS is_personal boolean DEFAULT false;

CREATE TABLE IF NOT EXISTS capstone_workspace_members (
    workspace_name text NOT NULL REFERENCES capstone_workspaces(name) ON DELETE CASCADE,
    user_id text NOT NULL,
    role text NOT NULL DEFAULT 'viewer', -- 'owner' | 'editor' | 'viewer'
    added_by text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (workspace_name, user_id)
);
CREATE INDEX IF NOT EXISTS capstone_workspace_members_user_idx
    ON capstone_workspace_members (user_id, workspace_name);
```

All migrations use `CREATE TABLE IF NOT EXISTS`, `CREATE INDEX IF NOT EXISTS`, and `ALTER TABLE ... ADD COLUMN IF NOT EXISTS` with nullable or `DEFAULT` columns only — zero `DROP`, `RENAME`, `ALTER TYPE`, or `SET NOT NULL`.

---

## 4. Security & Session Mechanics

1. **Password Hashing**: Python stdlib `hashlib.scrypt` (`n=16384, r=8, p=1`, 16-byte random salt), serialized as `scrypt$16384$8$1$<salt_b64>$<dk_b64>`, verified with `hmac.compare_digest`. Minimum password length: 8 characters.
2. **Session Cookies**:
   - Token generated via `secrets.token_urlsafe(32)`; only `hashlib.sha256(token.encode('utf-8')).hexdigest()` is persisted.
   - Cookie `capstone_session` flags: `HttpOnly`, `SameSite=Lax`, `Path=/`, `Max-Age=<ttl>` (default 7 days), and `Secure` when `CAPSTONE_AUTH_COOKIE_SECURE=true` (or request scheme is HTTPS).
3. **Bootstrap Admin Security**:
   - `POST /api/v1/auth/bootstrap` uses `pg_advisory_xact_lock` to ensure at most one first-run admin is created.
   - When `CAPSTONE_AUTH_BOOTSTRAP_SECRET` is configured (or on non-loopback requests when configured), callers must supply matching `bootstrap_secret` or `Authorization: Bearer <operator_token>`.
4. **CSRF Protection**:
   - Cookie-authenticated mutating requests (`POST`, `PUT`, `PATCH`, `DELETE`) in `account` mode must include a valid allowlisted `Origin` (or same-host origin) AND at least one explicit non-simple header (`X-Capstone-CSRF: 1`, `Capstone-Thread-Version`, or `Content-Type: application/json`).
   - CORS responses emit `Access-Control-Allow-Credentials: true` only when `Origin` is in `allowed_origins`, and include `X-Capstone-CSRF` in `Access-Control-Allow-Headers`.
5. **Identity Provider Boundary (`auth_providers.py`)**:
   - `IdentityProvider` Protocol exposes `provider_id`, `authenticate_credentials`, and `authenticate_request`.
   - `LocalPasswordProvider` handles local username/password + cookie sessions.
   - `ProxyHeaderIdentityProvider` checks a configured trusted reverse-proxy header (`CAPSTONE_SSO_USER_HEADER`) only when `CAPSTONE_SSO_TRUSTED_PROXY=true` and `CAPSTONE_SSO_PROXY_SECRET` matches `X-Capstone-Proxy-Secret`, auto-provisioning/linking accounts by `(auth_provider, external_subject)`. Disabled by default.

---

## 5. Workspace Ownership & RBAC Matrix

### 5.1 Personal Private Workspaces
- On bootstrap, user creation, or login, `ensure_personal_workspace(user_id, username, display_name)` idempotently creates a private workspace `personal-<username>` (sanitized, unique, `visibility='private'`, `is_personal=true`, `owner_user_id=user_id`, display name `<display_name> 的空间`) and inserts an `owner` row in `capstone_workspace_members`.
- Personal workspaces cannot be archived (`workspace_personal_cannot_archive`) or converted to `shared`.

### 5.2 Shared Workspaces & Legacy Compatibility
- Existing workspaces (`enterprise`, `空间-*`, etc.) default to `visibility='shared'`, `owner_user_id=NULL`, `is_personal=false`.
- **Role resolution (`resolve_user_role(workspace_name, user_id, is_admin)`)**:
  - `private` workspace: explicit `capstone_workspace_members` role (or `'owner'` if `owner_user_id == user_id`); otherwise `None` (`403 workspace_forbidden`).
  - `shared` workspace with explicit members or `owner_user_id`: explicit member role (or `'owner'` for global `admin` on shared workspaces when managing); non-members receive `None` unless the workspace is an unowned legacy shared workspace (`owner_user_id IS NULL` and zero explicit rows in `capstone_workspace_members`), in which case authenticated users default to `'editor'` and admins to `'owner'`.
- **Last-owner invariant**: Removing or demoting the last `owner` of a workspace raises `409 workspace_last_owner_required`.

### 5.3 HTTP Enforcement (`host_api.py` & `workspace_http.py`)

| Action / Endpoint | `owner` | `editor` | `viewer` | Non-member |
| --- | --- | --- | --- | --- |
| Read threads / products / Data Map / Context | Allow | Allow | Allow | `403 workspace_forbidden` |
| Create thread / send command / upload / mutate pins / gateway lock | Allow | Allow | `403 workspace_read_only` | `403 workspace_forbidden` |
| Rename / archive / change visibility / manage members (`PATCH`, `PUT/DELETE /members`) | Allow (or global `admin` on shared) | `403` | `403` | `403` |
| List workspaces (`GET /api/v1/workspaces`) | Returns accessible workspaces + `visibility`, `is_personal`, `my_role`, `member_count` | Same | Same | Excludes unauthorized private/restricted workspaces |

`Authorization: Bearer <operator_token>` continues to act as superuser (`operator:authenticated`) across endpoints for internal workers, CLI, and automated tests.

---

## 6. HTTP Contracts

- `POST /api/v1/auth/bootstrap` → `201` `{ schema: 'capstone-auth-me/1', authenticated: true, user: ... }` + `Set-Cookie`
- `POST /api/v1/auth/login` → `200` `{ schema: 'capstone-auth-me/1', authenticated: true, user: ... }` + `Set-Cookie`
- `POST /api/v1/auth/logout` → `200` `{ schema: 'capstone-auth-logout/1', ok: true }` + cleared cookie
- `GET /api/v1/auth/me` → `200` `{ schema: 'capstone-auth-me/1', mode, authenticated, bootstrap_required, user }`
- `POST /api/v1/auth/password` → `200` `{ schema: 'capstone-auth-password/1', ok: true }` (revokes other sessions)
- `PATCH /api/v1/auth/preferences` → `200` `{ schema: 'capstone-auth-me/1', authenticated: true, user: ... }`
- `GET /api/v1/admin/users`, `POST /api/v1/admin/users`, `PATCH /api/v1/admin/users/{user_id}` → `capstone-admin-users/1` / `capstone-admin-user/1` (never returns `password_hash`)
- `GET /api/v1/workspaces/{name}/members`, `PUT /api/v1/workspaces/{name}/members/{user_id}`, `DELETE /api/v1/workspaces/{name}/members/{user_id}`, `GET /api/v1/workspaces/{name}/member-candidates?q=...` → `capstone-workspace-members/1`

---

## 7. Frontend Architecture (`packages/capstone-app`)

1. **`threadAccess.ts` & `threadHttpTransport.ts`**:
   - Extend `ThreadAccessMode` to `'open' | 'operator' | 'account'` and maintain reactive `AuthSessionInfo`.
   - Use `credentials: 'include'` and `X-Capstone-CSRF: 1` when `mode === 'account'` (leaving `open`/`operator` modes unchanged).
   - Emit an auth-expired event on unexpected `401` in `account` mode without clearing composer draft text.
2. **`AuthGate.tsx` & `authGate.css`**:
   - Editorial Warm Paper + Deep Pine Green login and first-run admin bootstrap view (`workbenchChrome.css` tokens, SVG icons only, WCAG AA).
   - Routes user after login/bootstrap to `?workspace=` (if permitted), `user.default_workspace`, or `user.personal_workspace`, rotating session cache namespace (`rotateStorageNamespace()`).
3. **`AccountMenu.tsx` & `AdminUsersModal.tsx`**:
   - Compact sidebar footer/header control visible only in `account` mode: displays `display_name`, role badge (`管理员`/`成员`), password change dialog, admin user management dialog, and sign-out action.
4. **`WorkspaceSwitcher.tsx`**:
   - Groups workspaces into **个人空间** and **共享空间** with `Lock` / `Users` SVG icons and role badges (`所有者` / `编辑` / `只读`).
   - Adds `私有 / 共享` selector in "新建工作空间" when in `account` mode.
   - Adds **成员管理** inside "管理当前空间" for `owner` / `admin` on non-personal shared/private spaces (candidate search, role assignment, removal).
   - Displays a clear read-only badge and disables mutating actions gracefully when `my_role === 'viewer'`.
5. **`ThreadLiveEntry.tsx` & `WorkspaceNavigationFrame.tsx`**:
   - Gates unauthenticated `account` mode via `<AuthGate />`, preserves `open` and `operator` (`TokenPrompt`) flows intact, and renders a friendly recovery card with one-click jump to `personal_workspace` / `default_workspace` on `403 workspace_forbidden`.
