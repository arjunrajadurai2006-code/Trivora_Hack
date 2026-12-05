"""Comprehensive end-to-end verification suite for PROJECT ECHO.

Run against live Next.js + FastAPI servers:
    cd PROJECT-ECHO/backend
    ./.venv/Scripts/python.exe ../scripts/verify_full_system.py --base-url http://localhost:3000
"""

from __future__ import annotations

import argparse
import sys
from typing import Any

import httpx


def check(results: list[dict[str, Any]], name: str, ok: bool, detail: str = "") -> None:
    status = "PASS" if ok else "FAIL"
    results.append({"name": name, "ok": ok, "detail": detail})
    print(f"[{status}] {name}" + (f" -> {detail}" if detail else ""))


def run_suite(base_url: str, backend_url: str) -> int:
    results: list[dict[str, Any]] = []
    base = base_url.rstrip("/")
    be = backend_url.rstrip("/")

    # ------------------------------------------------------------------
    # 1. Server Identity & Core Infrastructure Health
    # ------------------------------------------------------------------
    with httpx.Client(trust_env=False, timeout=20.0) as raw:
        try:
            r_proxy = raw.get(f"{base}/api/health")
            ct = r_proxy.headers.get("content-type", "")
            is_integrated_fe = r_proxy.status_code == 200 and "application/json" in ct
            check(
                results,
                "1.1 Frontend /api/health proxy",
                is_integrated_fe,
                f"status={r_proxy.status_code} ct={ct}"
                + (" (WRONG SERVER on port? Old frontend without /api rewrite!)" if not is_integrated_fe else ""),
            )
            if not is_integrated_fe:
                print("\nABORTING: Frontend URL is not serving the integrated PROJECT-ECHO/frontend app.")
                return 2
        except Exception as exc:
            check(results, "1.1 Frontend /api/health proxy", False, repr(exc))
            return 2

        for path, label in [
            ("/api/v1/health/database", "1.2 Supabase PostgreSQL & pgvector"),
            ("/api/v1/health/storage", "1.3 Supabase Storage bucket"),
            ("/api/v1/health/adaption", "1.4 Adaption Labs API connectivity"),
            ("/api/v1/health/models", "1.5 Embedding model (BGE-small)"),
        ]:
            r = raw.get(f"{be}{path}")
            body = r.json() if "json" in r.headers.get("content-type", "") else {}
            ok = r.status_code == 200 and bool(body.get("connected", body.get("embedding_loaded", True)))
            check(results, label, ok, f"status={r.status_code} body={str(body)[:140]}")

    # ------------------------------------------------------------------
    # 2. Authentication, Middleware Redirects & Separate Role Sessions
    # ------------------------------------------------------------------
    with httpx.Client(base_url=base, trust_env=False, timeout=20.0, follow_redirects=False) as anon:
        r_unauth_api = anon.get("/api/dashboard")
        check(results, "2.1 Unauthenticated API rejected (401)", r_unauth_api.status_code == 401, f"status={r_unauth_api.status_code}")

        r_unauth_page = anon.get("/admin")
        loc = r_unauth_page.headers.get("location", "")
        check(results, "2.2 Unauthenticated page redirects to /login", r_unauth_page.status_code == 307 and loc.startswith("/login"), f"loc={loc}")

    role_sessions: dict[str, httpx.Client] = {}
    role_users: dict[str, dict[str, Any]] = {}
    for role in ("ADMIN", "MANAGER", "EMPLOYEE"):
        client = httpx.Client(base_url=base, trust_env=False, timeout=60.0, follow_redirects=False)
        r_login = client.post("/api/auth/demo-login", json={"role": role})
        r_sess = client.get("/api/auth/session")
        u = r_sess.json().get("user") if r_sess.status_code == 200 else {}
        role_sessions[role] = client
        role_users[role] = u or {}
        check(
            results,
            f"2.3 Demo login & session ({role})",
            r_login.status_code == 200 and r_sess.status_code == 200 and u.get("role") == role,
            f"email={u.get('email')} org={u.get('organizationId')} projects={len(u.get('projectIds', []))}",
        )

    try:
        admin = role_sessions["ADMIN"]
        manager = role_sessions["MANAGER"]
        emp = role_sessions["EMPLOYEE"]

        # ------------------------------------------------------------------
        # 3. RBAC & Separate Role Dashboards / Scoping
        # ------------------------------------------------------------------
        check(results, "3.1 EMPLOYEE blocked /api/insights (403)", emp.get("/api/insights").status_code == 403)
        check(results, "3.2 EMPLOYEE blocked /api/admin/users (403)", emp.get("/api/admin/users").status_code == 403)
        check(results, "3.3 EMPLOYEE blocked POST /api/projects (403)", emp.post("/api/projects", json={"name": "No", "description": "Denied"}).status_code == 403)
        check(results, "3.4 EMPLOYEE /admin page redirect (/unauthorized)", emp.get("/admin").headers.get("location", "").startswith("/unauthorized"))

        check(results, "3.5 MANAGER allowed /api/insights (200)", manager.get("/api/insights").status_code == 200)
        check(results, "3.6 MANAGER blocked /api/admin/users (403)", manager.get("/api/admin/users").status_code == 403)
        check(results, "3.7 MANAGER /admin page redirect (/unauthorized)", manager.get("/admin").headers.get("location", "").startswith("/unauthorized"))

        d_admin = admin.get("/api/dashboard").json()
        d_emp = emp.get("/api/dashboard").json()
        check(
            results,
            "3.8 Separate dashboard stats loaded per role",
            "stats" in d_admin and "stats" in d_emp,
            f"admin_docs={d_admin.get('stats', {}).get('totalDocuments')} emp_docs={d_emp.get('stats', {}).get('totalDocuments')}",
        )

        # Demo mode locks check
        r_set_lock = admin.patch("/api/admin/settings", json={"orgName": "Blocked in Demo"})
        r_usr_lock = admin.post("/api/admin/users", json={"email": "x@y.com", "password": "Password123!", "fullName": "X", "department": "Eng", "role": "EMPLOYEE"})
        check(results, "3.9 Demo mode locks org settings & user provisioning", r_set_lock.status_code == 403 and r_usr_lock.status_code == 403)

        # ------------------------------------------------------------------
        # 4. Core Features: Projects, Library Upload, Storage, Adaption AI, Graph
        # ------------------------------------------------------------------
        projs = admin.get("/api/projects").json().get("projects", [])
        check(results, "4.1 Projects list", len(projs) > 0, f"count={len(projs)}")
        pid = projs[0]["id"]

        # Library + Upload + Signed URL + Document detail
        r_up = admin.post(
            "/api/documents/upload",
            data={"projectId": pid, "title": "Verify System Note", "category": "Runbook", "submissionStatus": "SUBMITTED"},
            files={"file": ("verify_system.txt", b"Adaption Labs deepseek-v4-flash handles RAG. PgBouncer fix: prepare_threshold=None on port 6543.", "text/plain")},
        )
        up_doc = (r_up.json() or {}).get("document", {}) if r_up.status_code in (200, 201) else {}
        doc_id = up_doc.get("id") or up_doc.get("document_id")
        r_dl = admin.get(f"/api/documents/{doc_id}/download") if doc_id else None
        r_detail = admin.get(f"/api/documents/{doc_id}") if doc_id else None
        check(
            results,
            "4.2 Document upload + signed URL + detail chunks",
            bool(doc_id and r_dl and r_dl.status_code == 200 and r_dl.json().get("url") and r_detail and r_detail.status_code == 200),
            f"doc_id={doc_id}",
        )

        # Check Library review status join (known audit gap detector)
        lib_docs = admin.get("/api/documents").json().get("documents", [])
        has_sub_obj = any(d.get("submission") is not None for d in lib_docs)
        check(results, "4.3 Library review status join populated", has_sub_obj, f"docs={len(lib_docs)} has_submission_obj={has_sub_obj}")

        # AI Knowledge Assistant (Adaption + BGE-small + Citations)
        r_ai = admin.post(
            "/api/assistant/query",
            json={"question": "How did we fix DuplicatePreparedStatement on port 6543?"},
        )
        ai_data = r_ai.json() if r_ai.status_code == 200 else {}
        ai_msg = ai_data.get("message", {})
        conv_id = ai_data.get("conversationId")
        check(
            results,
            "4.4 Adaption RAG Assistant response + citations",
            r_ai.status_code == 200 and len(ai_msg.get("content", "")) > 20 and len(ai_msg.get("citations", [])) > 0,
            f"citations={len(ai_msg.get('citations', []))} len={len(ai_msg.get('content', ''))}",
        )

        # Reload conversation metadata preservation check
        r_conv = admin.get(f"/api/assistant/conversations/{conv_id}") if conv_id else None
        reloaded_msgs = (r_conv.json() or {}).get("messages", []) if r_conv and r_conv.status_code == 200 else []
        last_reloaded = reloaded_msgs[-1] if reloaded_msgs else {}
        check(
            results,
            "4.5 Reloaded conversation preserves structured fields",
            bool(last_reloaded) and ("ai_interpretation" in last_reloaded or "follow_ups" in last_reloaded),
            f"keys={list(last_reloaded.keys())}",
        )

        # Forgotten Knowledge Discovery
        r_disc = admin.get("/api/discoveries")
        r_scan = admin.post(
            "/api/discoveries/scan",
            json={"projectId": pid, "title": "Port 6543 pool crash", "description": "psycopg3 throwing DuplicatePreparedStatement under transaction pooler load"},
        )
        check(
            results,
            "4.6 Forgotten Knowledge list & scan",
            r_disc.status_code == 200 and r_scan.status_code == 200 and len(r_disc.json().get("alerts", [])) > 0,
            f"alerts={len(r_disc.json().get('alerts', [])) if r_disc.status_code == 200 else r_disc.status_code}",
        )

        # Knowledge Graph & Solution Verification check
        r_graph = admin.get("/api/graph")
        g_nodes = r_graph.json().get("nodes", []) if r_graph.status_code == 200 else []
        sol_nodes = [n for n in g_nodes if n.get("type") == "solution"]
        check(results, "4.7 Knowledge Graph populated", r_graph.status_code == 200 and len(g_nodes) > 0, f"nodes={len(g_nodes)}")
        if sol_nodes:
            r_ver = admin.patch("/api/knowledge/solutions", json={"id": sol_nodes[0]["id"], "verified": True})
            check(results, "4.8 Graph solution Verify button endpoint", r_ver.status_code == 200, f"status={r_ver.status_code} {r_ver.text[:80]}")

        # Submissions + Review + Timeline + Reports + Conflicts
        r_sub = admin.post("/api/submissions", json={"projectId": pid, "type": "report", "title": "Verify Note", "content": "Standardized retry backoff 250ms."})
        sid = (r_sub.json() or {}).get("submission", {}).get("id") if r_sub.status_code in (200, 201) else None
        r_rev = admin.post(f"/api/submissions/{sid}/review", json={"decision": "APPROVED", "reviewNotes": "Verified"}) if sid else None
        r_rep = admin.post("/api/reports", json={"projectId": pid, "reportType": "meeting_transcript", "title": "Verify Report", "body": "Captured system health baseline across Phoenix and Orion."})
        r_tl = admin.get("/api/timeline?projectId=ALL")
        check(
            results,
            "4.9 Submissions + Review + Reports + Timeline",
            bool(sid and r_rev and r_rev.status_code == 200 and r_rep.status_code in (200, 201) and r_tl.status_code == 200),
            f"timeline_events={len(r_tl.json().get('events', [])) if r_tl.status_code == 200 else r_tl.status_code}",
        )

        # Notifications, Preferences, Admin Audit Logs
        r_notif = admin.get("/api/notifications")
        r_pref = admin.get("/api/me/preferences")
        r_audit = admin.get("/api/admin/audit-logs")
        check(
            results,
            "4.10 Notifications + Preferences + Audit Logs",
            r_notif.status_code == 200 and r_pref.status_code == 200 and r_audit.status_code == 200,
        )

        # ------------------------------------------------------------------
        # 5. Next.js SSR Page Render Verification
        # ------------------------------------------------------------------
        pages_ok = True
        failed_pages: list[str] = []
        for route in ["/", "/projects", "/library", "/assistant", "/discovery", "/graph", "/submissions", "/timeline", "/insights", "/admin", "/settings"]:
            pr = admin.get(route)
            if pr.status_code != 200 or "__next_error__" in pr.text:
                pages_ok = False
                failed_pages.append(f"{route}:{pr.status_code}")
        check(results, "5.1 All 11 authenticated Next.js routes render HTTP 200", pages_ok, ", ".join(failed_pages) or "all 11 OK")

    finally:
        for c in role_sessions.values():
            c.close()

    passed = sum(1 for r in results if r["ok"])
    failed = len(results) - passed
    print(f"\nSUMMARY: {passed}/{len(results)} passed, {failed} failed/flagged.")
    return 0 if failed == 0 else 1


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify full PROJECT ECHO stack")
    parser.add_argument("--base-url", default="http://localhost:3000", help="Integrated Next.js URL")
    parser.add_argument("--backend-url", default="http://127.0.0.1:8000", help="FastAPI backend URL")
    args = parser.parse_args()
    sys.exit(run_suite(args.base_url, args.backend_url))


if __name__ == "__main__":
    main()
