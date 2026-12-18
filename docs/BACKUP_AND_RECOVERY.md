# ArthaDesk v0.7.2 — Backup & Recovery Reference (`docs/BACKUP_AND_RECOVERY.md`)

**Safety Invariant:** `LIVE_ORDER_EXECUTION_ENABLED=false` (Permanent Read-Only Groww Broker Integration)

---

## 1. Checkpoint & Repository Identity

| Field | Verified Value |
|---|---|
| **GitHub Repository URL** | `https://github.com/PrOffesOR20004/ArthaDesk` |
| **Git Remote Name & URL** | `arthadesk-backup` -> `https://github.com/PrOffesOR20004/ArthaDesk.git` |
| **Repository Owner** | `PrOffesOR20004` |
| **Repository Visibility** | **`PRIVATE`** (verified via `gh repo view` prior to push) |
| **Local Project Root** | `C:\Users\Hp\Desktop\StockPredic` |
| **Implemented Release Preserved** | `ArthaDesk v0.7.2` (`v0.7.3` & `v0.7.4` are `SPECIFICATION ONLY — NOT IMPLEMENTED`) |
| **Backup Timestamp (UTC)** | `2026-12-18T18:46:53Z` |
| **Backup Timestamp (IST)** | `2026-12-19T00:16:53+05:30` |
| **Stable Baseline Branch (`main`) SHA** | `5f500b6188f28e5e4243ae479020382d77a76a20` |
| **Immutable Backup Branch** | `backup/v0.7.2-before-v0.7.4` (`5f500b6188f28e5e4243ae479020382d77a76a20`) |
| **Immutable Recovery Tag** | `v0.7.2-pre-v0.7.4` (annotated tag `6f62917317439be187e2febaf4db2c53381e7936` -> commit `5f500b6188f28e5e4243ae479020382d77a76a20`) |
| **Future Development Branch** | `feature/v0.7.4-ai-first` (branched directly from `5f500b6188f28e5e4243ae479020382d77a76a20`) |
| **Committed Safe Files in Checkpoint** | `267` tracked source, migration, test, config, model artifact (`36` `.joblib` files, `9.42 MB`), and report files |

---

## 2. Independent Local Backup & Checksums (Stored Strictly Outside Git)

| Artifact | Local Path | Size / Count | SHA-256 / Verification |
|---|---|---:|---|
| **Local Source Snapshot** | `C:\Users\Hp\ArthaDesk_Backups\v0.7.2_pre_v0.7.4\source_snapshot` | `272` files | `272 / 272` SHA-256 bit-for-bit verified |
| **Source SHA-256 Manifest** | `C:\Users\Hp\ArthaDesk_Backups\v0.7.2_pre_v0.7.4\manifest\source_sha256_manifest.txt` | `272` entries | Complete file-by-file SHA-256 + JSON copy |
| **Model Artifacts Manifest** | `C:\Users\Hp\ArthaDesk_Backups\v0.7.2_pre_v0.7.4\manifest\model_artifacts_manifest.json` | `36` `.joblib` files (`9,872,242` bytes) | All 36 models committed cleanly (max file `1.20 MB`) & SHA-256 manifest recorded |
| **Reports Archive** | `C:\Users\Hp\ArthaDesk_Backups\v0.7.2_pre_v0.7.4\reports` | `74+` `.md` files | Complete copy of root & `docs/` reports |
| **PostgreSQL 17 Dump (Local Only)** | `C:\Users\Hp\ArthaDesk_Backups\v0.7.2_pre_v0.7.4\database\stockpredic_v0.7.2.dump` | `5,478,479` bytes (`5.22 MB`) | `196a96b17d705c26ac31cfab1a1f27f2fbc3d1ada15ff2186b27572df29db47d` · Validated via `pg_restore --list` (`307` archive entries, exit `0`) |

> **NEVER upload `stockpredic_v0.7.2.dump` or `.env` to GitHub.** The dump contains personal broker holdings, encrypted credentials, and historical observations.

---

## 3. Security & Secret Scan Results

- **Git History Before Backup:** `0` prior commits (`main` was uninitialised) -> zero historical secret leakage risk.
- **Automated Secret & PII Scan (`230` text/source/doc files scanned; zero secret values printed):**
  - Real API keys (Groww, Anthropic, OpenAI, Google, AWS, GitHub, Telegram): **`0`**
  - Fernet tokens / private keys / DB URLs with real passwords / PAN / phone PII: **`0`**
  - Personal financial CSV/XLSX/PDF exports or browser recordings: **`0`**
  - Only `2` benign synthetic dummy JWT strings inside `backend/tests/test_groww_connection_audit.py` (lines 94 & 260) specifically used to unit-test `SecretRedactingFilter`.
- **Files Deliberately Excluded from GitHub (`.gitignore` enforced & verified `0` staged):**
  - `.env` (local credentials, encryption key, database URL)
  - `.pgdata/` (live PostgreSQL 17 cluster data directory)
  - `backend/.venv/`, `frontend/node_modules/`, `frontend/.next/` (reproducible dependency & build caches)
  - `__pycache__/`, `.pytest_cache/`, `.mypy_cache/`, `.ruff_cache/`, `backend/stockpredic_backend.egg-info/`
  - Local database dumps (`*.dump`, `*.backup`, `*.sql.gz`, `*.sqlite`, `*.sqlite3`) and private key formats (`*.pem`, `*.key`, `*.p12`, `*.pfx`)

---

## 4. Exact Code Restoration Commands (Non-Destructive — Never Use `reset --hard` by Default)

### Option A: Create a Safe Recovery Branch from the Verified Tag (Recommended)
```powershell
git fetch arthadesk-backup --tags
git switch -c recovery/v0.7.2-restore v0.7.2-pre-v0.7.4
```

### Option B: Fresh Clone into a Clean Directory
```powershell
git clone --branch v0.7.2-pre-v0.7.4 https://github.com/PrOffesOR20004/ArthaDesk.git ArthaDesk-v0.7.2-restore
cd ArthaDesk-v0.7.2-restore
Copy-Item .env.example .env
# Populate local .env secrets manually (never commit .env)
```

### Option C: Restore Directly from Independent Local Snapshot
```powershell
# Verify manifest checksums before copying back:
Get-Content C:\Users\Hp\ArthaDesk_Backups\v0.7.2_pre_v0.7.4\manifest\backup_summary.json
```

---

## 5. Separate PostgreSQL 17 Database Restoration Procedure

Keep database restoration strictly separate from Git code checkout. **Always restore into a new/test database first to verify before touching production data:**

```powershell
# 1. Verify dump integrity before restoring
& "C:\Program Files\PostgreSQL\17\bin\pg_restore.exe" --list `
  "C:\Users\Hp\ArthaDesk_Backups\v0.7.2_pre_v0.7.4\database\stockpredic_v0.7.2.dump" | Select-Object -First 25

# 2. Verify SHA-256 checksum matches 196a96b17d705c26ac31cfab1a1f27f2fbc3d1ada15ff2186b27572df29db47d
Get-FileHash "C:\Users\Hp\ArthaDesk_Backups\v0.7.2_pre_v0.7.4\database\stockpredic_v0.7.2.dump" -Algorithm SHA256

# 3. Restore into a separate verification database first (prompts for password or reads PGPASSWORD)
& "C:\Program Files\PostgreSQL\17\bin\createdb.exe" -h 127.0.0.1 -p 5433 -U postgres stockpredic_restore_test
& "C:\Program Files\PostgreSQL\17\bin\pg_restore.exe" -h 127.0.0.1 -p 5433 -U postgres `
  -d stockpredic_restore_test --no-owner --no-privileges `
  "C:\Users\Hp\ArthaDesk_Backups\v0.7.2_pre_v0.7.4\database\stockpredic_v0.7.2.dump"
```

---

## 6. Known Limitations
1. `gitleaks` CLI was not installed on this Windows host; security scanning was performed with an equivalent deterministic Python secret/PII/filename audit script across all `230` project text files (`0` real secret hits).
2. The PostgreSQL 17 dump is compressed (`-Fc -Z 6`) and stored strictly locally outside Git; add OS-level BitLocker / GPG encryption if moving the dump off this machine.
3. `frontend/tsconfig.tsbuildinfo` (TypeScript incremental cache) was included in the initial checkpoint commit; it contains zero secrets and can be ignored on future feature branches if desired.
