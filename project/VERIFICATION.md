# Verification Log

> Older entries prior to 2026-12-21 were rotated to `archive/project/VERIFICATION.full-2026-12-21.md` (do not read unless explicitly asked).

## Summary as of 2026-12-21 (`STUDIO_NO_SPEND=1`)

| Area | Latest Result | Evidence |
|---|---|---|
| Multi-account schedules & Alembic `0022` | SQLite + PG 18.3 upgrade/check/downgrade/upgrade exit 0; 23 PG18 pytest cases passed (0 skipped); 26 Playwright tests passed; Vitest 24 passed; web build clean; ruff clean | `project/PROJECT_STATE.yaml` (`multi_account_schedules_split_1221`) |
| Motion safeguards (Manim & Remotion, WSL `runsc`) | 51 pytest passed (Unix perm check skipped on Windows); native Linux guard script passed; 4 deadline trials exited at 12.09–12.21s; both graph cases passed in 300.08s | `.studio-data/guard/sandbox-verification.zip` |
| Final offline audit | 407 Python cases reconciled across environments; 47-case confirm repeat passed in 49.46s; web build + 24 unit + 22 Playwright passed; ruff, `git diff --check`, and Compose validations passed | `project/FINAL_OFFLINE_AUDIT.md`, `.studio-data/final-audit/coverage.json` |
| Live cloud / hosted / publishing / human benchmark | **Pending external authorization & credentials** | `product/ACCEPTANCE.md` |

## Standard Verification Commands

```powershell
.\.venv\Scripts\ruff.exe check backend tests quality
.\.venv\Scripts\python.exe -m pytest -q
npm --prefix web run build
npm --prefix web run test:unit
npm --prefix web test
```
