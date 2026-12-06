# ADR-003: n8n reaches ERPNext over a shared Docker network

Status: accepted · Date: 2026-12-05

**Problem.** n8n called ERPNext via `host.docker.internal:8080`. On Docker Desktop some requests silently disappeared: no error, no response, the email just hung. It happened twice before the cause was found.
**Options.** A) add retries and timeouts: hides the problem, and retries are unsafe for POST (ADR-001). B) run both in one compose file: couples two independent stacks. C) attach n8n to ERPNext's existing network and call the container by name.
**Decision.** C. n8n joins `erpnext_frappe_network` and uses `http://erpnext-frontend-1:8080`: container to container, no host hop.
**Enforced by.** `docker-compose.yml` (`networks: [default, erpnext]`); three clean 12/12 e2e runs after the change; e2e runs on every `verify full`.
