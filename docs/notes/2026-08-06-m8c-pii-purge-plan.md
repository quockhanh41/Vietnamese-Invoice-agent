# PII Git-History Purge Plan (M8-C §4)

> **Status**: **PLAN ONLY — NOT EXECUTED.** Rewriting `origin`'s git history is irreversible and requires explicit user go-ahead (`execute` or `decline`).  
> **Audit date**: 2026-08-06 (verified against live `HEAD` and full git object history).

---

## 1. Live Audit Findings (What Was Already Purged vs. What Remains)

### A. Already purged in M6-A (commit `6afde62`, 2026-08-02)
- All six vendor PDFs (`tests/fixtures/real_samples_pdf/{evn,ktx-b,luyen-noi,phongvu,viettelpost,vina-link}.pdf`): **`git rev-list --objects --all | grep -i '\.pdf'` returns 0 objects**.
- Real tax code `0100109106`: purged by M6-A's `git filter-repo --replace-text` run.

### B. Still reachable in git history AND present in `HEAD`
Three pre-anonymisation real tax codes documented in `docs/Plan_Project_F_2026-07-25.md` (lines 622–624) were **NOT** included in M6-A's redaction list:
- `0104093672`
- `0304998358-042`
- `052098014618`

Verified via `git log --all -G "0104093672|0304998358-042|052098014618" --oneline --name-only`:

| Commit | Date | Files containing one or more of the 3 tax codes |
|---|---|---|
| `aca044c` | M1 | `docs/Plan_Project_F_2026-07-25.md` |
| `4492abc` | M1 | `docs/superpowers/specs/2026-07-27-xml-extraction-design.md` |
| `0f1165a` | M1 | `docs/superpowers/plans/2026-07-27-xml-extraction.md` |
| `3c10ca2` | M1 | `src/invoice_agent/extraction/models.py`, `tests/fixtures/synthetic/tdiep_envelope_distinct.xml`, `tests/fixtures/synthetic/tdiep_two_invoices.xml`, `tests/test_xml_parser.py` |
| `fab5ef5` | M1 | Replaced them in code/fixtures/specs/plans with anonymised values |
| `ddd79d4` | M2-A | `docs/Plan_Project_F_2026-07-25.md` (redaction note at lines 622–624 quotes all 3 strings verbatim in `HEAD`) |

> **Critical constraint learned from M6-C**: M6-A's `--replace-text` inadvertently rewrote `scripts/generator/templates/hdon.xml.j2` because the target token appeared there, breaking corpus reproducibility (`0/285` XML matched `--seed 42`) for three days. None of the three strings above appear in `scripts/generator/`, verified via `git grep`, and `tests/test_corpus_reproducible.py` must be run immediately after any rewrite.

---

## 2. Exact Purge Procedure (If You Approve Execution)

### Step 1 — Create an off-repo backup mirror first
```bash
git clone --mirror https://github.com/quockhanh41/Vietnamese-Invoice-agent.git /tmp/vietnamese-invoice-agent-backup-m8c.git
```

### Step 2 — Scrub the three pre-anonymisation tax codes from all history & `HEAD`
```bash
cat > /tmp/m8c-pii-redactions.txt <<'EOF'
0104093672==>REDACTED-MST-10
0304998358-042==>REDACTED-MST-BRANCH
052098014618==>REDACTED-MST-12
EOF

# Run on a fresh clone (recommended by git-filter-repo)
git clone --no-local . /tmp/vietnamese-invoice-agent-clean
cd /tmp/vietnamese-invoice-agent-clean
git filter-repo --replace-text /tmp/m8c-pii-redactions.txt --force
```

### Step 3 — Verify locally BEFORE force-pushing
```bash
# 1. All three tax codes must return empty across all refs and commits
git log --all -S "0104093672" --oneline
git log --all -S "0304998358-042" --oneline
git log --all -S "052098014618" --oneline

# 2. Still zero PDFs anywhere in git history
git rev-list --objects --all | grep -i '\.pdf' || echo "ZERO_PDFS"

# 3. Run gitleaks over full rewritten history
docker run --rm -v "$PWD:/repo" ghcr.io/gitleaks/gitleaks:latest detect --source=/repo --redact -v

# 4. Run full test suite & corpus reproducibility check (prevents M6-A template regression)
make generate && API_BASE_URL=http://127.0.0.1:59999 make check
```

### Step 4 — Force-push (irreversible)
```bash
git remote add origin https://github.com/quockhanh41/Vietnamese-Invoice-agent.git
git push origin --force --all
git push origin --force --tags
```

---

## 3. Operational Impact & GitHub Retention Caveats

1. **Every existing clone breaks**: all commit SHAs from `aca044c` onward will change. Anyone with a local clone (including your own working tree) must re-clone or `git fetch origin && git reset --hard origin/main`, and every CI run/commit SHA referenced by earlier notes will become unreachable unless kept in the backup mirror.
2. **GitHub unreachable object cache**: force-pushing removes refs, **not immediately cached blobs** — GitHub retains unreachable objects until garbage collection runs (and any cached PR/workflow view or fork created while the repo was public can retain old commits). If the repo was ever public before purging, rotate/treat those three vendor tax-code exposures accordingly and contact GitHub Support to purge cached views if required.

---

## 4. Decision Required From User

Please choose one of two explicit outcomes (recorded rather than left silent):
- **Option A — Execute**: confirm you want to run Steps 1–4 above (knowing all SHAs from `aca044c` onward will be rewritten and force-pushed).
- **Option B — Decline / Accept Risk**: keep history intact (accepting that the 3 historical tax codes remain in git history while all 6 vendor PDFs and `0100109106` are already purged), and we record that decision explicitly in M8-C's note and `docs/Plan_Project_F_2026-07-25.md`.
