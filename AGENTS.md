# EvidenceForge development constraints

- Treat `Project-Description.docx` and `Clarifications - EvidenceForge .docx` as the only authoritative requirements.
- Keep development focused on the current milestone: simple, functional, maintainable code.
- Preserve the root `.env`; never expose its secrets or commit it.
- Do not add Docker, Redis, Celery, background workers, authentication, CI/CD, or unnecessary infrastructure.
- Do not fabricate AI responses or add recursive agent loops.
- External API requests need explicit timeouts and at most one retry.
- Do not silently swallow errors; report meaningful failures.
- Do not implement features outside the requested milestone.
- Keep validation bounded; do not run extensive test suites, benchmarks, browser automation, or repeated LLM evaluations.
