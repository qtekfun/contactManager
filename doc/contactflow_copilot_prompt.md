# ContactFlow — Copilot Master Prompt

> Paste this file as context in GitHub Copilot Chat (VSCode) and follow the numbered phases.
> Each phase ends with a checkpoint before moving to the next.

---

## Project overview

Build **ContactFlow**: a local desktop tool (Windows + Linux) that:
- Reads one or more `.vcf` (vCard) files as input
- Normalises all contact fields
- Detects duplicates using a composite scoring engine
- Auto-merges high-confidence duplicates, asks the user for medium-confidence ones
- Optionally enriches contacts from a LinkedIn connections CSV export
- Exports a single clean `.vcf` file compatible with Android, iOS, Google Contacts and Outlook
- Keeps a `merge_log.json` with every change, reversible

**Interface:** web local (FastAPI backend + single-page HTML frontend, opens automatically in the browser). Works on Windows and Linux without extra installs beyond `pip`.

**Language:** Python 3.11+. All code, comments, docstrings, commit messages and file names in **English**.

---

## Repository structure to create

```
contactflow/
├── pyproject.toml
├── README.md
├── config.toml                  # user-editable thresholds and settings
├── contactflow/
│   ├── __init__.py
│   ├── main.py                  # CLI entrypoint + FastAPI app launcher
│   ├── parser.py                # vCard parser and multi-file loader
│   ├── normaliser.py            # field normalisation (phone, name, email)
│   ├── scorer.py                # composite duplicate scoring engine
│   ├── merger.py                # auto-merge and conflict resolution logic
│   ├── enricher.py              # optional LinkedIn CSV enrichment
│   ├── exporter.py              # vCard writer + merge_log.json writer
│   ├── models.py                # dataclasses / Pydantic models
│   └── api/
│       ├── __init__.py
│       ├── routes.py            # FastAPI routes
│       └── static/
│           ├── index.html       # single-page UI
│           ├── app.js
│           └── style.css
├── tests/
│   ├── test_parser.py
│   ├── test_normaliser.py
│   ├── test_scorer.py
│   └── test_merger.py
└── .github/
    └── workflows/
        └── ci.yml               # lint + test on push
```

---

## Phase 1 — Project scaffold and models

**Prompt to send to Copilot:**

```
Create the full repository structure for ContactFlow as specified above.

1. `pyproject.toml` using setuptools. Dependencies:
   - fastapi>=0.111
   - uvicorn[standard]>=0.29
   - vobject>=0.9.6
   - rapidfuzz>=3.9
   - phonenumbers>=8.13
   - pydantic>=2.7
   - tomllib (stdlib on 3.11+)
   - pandas>=2.2  (for LinkedIn CSV enrichment)

2. `config.toml` with these defaults:
   [scoring]
   auto_merge_threshold = 0.90
   review_threshold = 0.65

   [enrichment]
   linkedin_csv_path = ""  # absolute path to LinkedIn Connections.csv export

   [export]
   output_path = "contacts_clean.vcf"
   log_path = "merge_log.json"

3. `contactflow/models.py` — define these Pydantic v2 models:
   - `ContactField`: value: str, source: str (filename the field came from)
   - `Contact`: id (uuid4 str), full_name, phones, emails, org, note, photo_url — all as list[ContactField] except id
   - `DuplicatePair`: contact_a: Contact, contact_b: Contact, score: float, auto_merged: bool
   - `MergeLogEntry`: timestamp, contact_a_id, contact_b_id, score, result_contact: Contact, auto: bool

All models must have `model_config = ConfigDict(frozen=False)`.
```

---

## Phase 2 — Parser and normaliser

**Prompt to send to Copilot:**

```
Implement `contactflow/parser.py` and `contactflow/normaliser.py`.

### parser.py
- `load_vcf_files(paths: list[Path]) -> list[Contact]`
  - Accepts a list of .vcf file paths (each may contain multiple vCards)
  - Uses `vobject` to parse each file
  - Maps vCard fields to the Contact model:
    - FN → full_name
    - TEL (all entries) → phones
    - EMAIL (all entries) → emails
    - ORG → org
    - NOTE → note
    - PHOTO (URL type) → photo_url
  - Sets `source` on each ContactField to the filename (not the full path)
  - Generates a uuid4 id for each contact
  - Returns deduplicated list (exact vCard UID match = same contact)

### normaliser.py
- `normalise_contact(contact: Contact) -> Contact`
  - Phones: parse with `phonenumbers` library, format to E.164 (+34XXXXXXXXX).
    If parsing fails, keep original value but strip non-digit chars except leading +.
  - Emails: lowercase, strip whitespace
  - Names: strip extra whitespace, title-case, remove non-printable chars.
    Store a normalised_key (lowercase, NFD-decomposed, ASCII-only) as a private
    attribute `_name_key` for scoring use.
  - Returns a new Contact (do not mutate in place)

- `normalise_all(contacts: list[Contact]) -> list[Contact]`
  - Applies normalise_contact to all entries
  - Removes contacts where full_name is empty AND phones is empty AND emails is empty
```

---

## Phase 3 — Scoring engine

**Prompt to send to Copilot:**

```
Implement `contactflow/scorer.py`.

### Composite scoring logic

`score_pair(a: Contact, b: Contact) -> float` — returns 0.0 to 1.0

Score is a weighted average of three sub-scores:

1. **Name score** (weight 0.40)
   - Use `rapidfuzz.fuzz.token_sort_ratio` on the `_name_key` of both contacts
   - Normalise to 0.0–1.0

2. **Phone score** (weight 0.40)
   - If either contact has no phones → 0.0
   - Take the best match between any phone pair using exact string match on E.164
   - 1.0 if any exact match, 0.0 otherwise

3. **Email score** (weight 0.20)
   - Same logic as phone but on lowercase emails

Final: `score = 0.40 * name + 0.40 * phone + 0.20 * email`

Special override: if phone exact match AND email exact match → score = 1.0 regardless of name.

### Candidate generation

`find_candidate_pairs(contacts: list[Contact], thresholds: dict) -> list[DuplicatePair]`
- Do NOT do O(n²) brute force for large lists.
- Use a blocking strategy: group contacts by first token of name (lowercased).
  Only score pairs within the same block OR across blocks if they share a phone or email.
- Build a phone index and email index for fast cross-block lookup.
- Return list of DuplicatePair with score and auto_merged=False (merger sets this).
- Sort by score descending.
- Thresholds come from config: auto_merge_threshold and review_threshold.
  Pairs below review_threshold are excluded from the returned list entirely.
```

---

## Phase 4 — Merger

**Prompt to send to Copilot:**

```
Implement `contactflow/merger.py`.

### Merge strategy

`merge_contacts(a: Contact, b: Contact) -> Contact`
- Returns a new Contact combining both.
- For each field (phones, emails, org, note, photo_url):
  - Deduplicate by value (case-insensitive for emails, exact E.164 for phones)
  - Keep all unique values, preserving source attribution
- For full_name: keep the longer/more complete value. If equal length, keep `a`.
- The merged contact gets a new uuid4 id.

### Auto-merge pass

`run_auto_merge(contacts: list[Contact], pairs: list[DuplicatePair], threshold: float) -> tuple[list[Contact], list[MergeLogEntry]]`
- For pairs with score >= threshold:
  - Merge the two contacts
  - Remove both originals from the contact list, add the merged one
  - Mark pair.auto_merged = True
  - Append a MergeLogEntry
- Handle transitive merges: if A merged with B, and B also matches C, re-evaluate A+C.
- Return updated contact list and log entries.

### Review queue

`get_review_queue(pairs: list[DuplicatePair], auto_threshold: float, review_threshold: float) -> list[DuplicatePair]`
- Returns pairs where review_threshold <= score < auto_threshold
- These are surfaced to the user in the UI for manual decision
```

---

## Phase 5 — Enricher (optional, LinkedIn)

**Prompt to send to Copilot:**

```
Implement `contactflow/enricher.py`.

### LinkedIn CSV enrichment

LinkedIn exports connections as a CSV with columns:
First Name, Last Name, Email Address, Company, Position, Connected On

`enrich_from_linkedin(contacts: list[Contact], csv_path: Path) -> list[Contact]`
- Load the CSV with pandas
- For each LinkedIn row, build a full name = "First Last"
- Try to match against existing contacts using the same name scoring from scorer.py
  (use rapidfuzz token_sort_ratio, threshold 0.85)
- If matched:
  - Add the LinkedIn email if not already present (source="linkedin")
  - Add or update org field with "Company – Position" if contact has no org (source="linkedin")
- If no match: skip (do not create new contacts from LinkedIn)
- Return updated contacts list
- Log how many contacts were enriched to stdout

`enrich_from_linkedin` must be a no-op (returns contacts unchanged) if csv_path is empty or the file does not exist.
```

---

## Phase 6 — Exporter

**Prompt to send to Copilot:**

```
Implement `contactflow/exporter.py`.

### vCard writer

`export_vcf(contacts: list[Contact], output_path: Path) -> None`
- Write a valid vCard 3.0 file (most compatible with Android, iOS, Google, Outlook)
- One vCard per contact
- Map Contact fields back to vCard:
  - full_name → FN and N (split on last space for N family/given)
  - phones → TEL;TYPE=CELL entries
  - emails → EMAIL entries
  - org → ORG
  - note → NOTE
  - photo_url → PHOTO;VALUE=URI
- Each vCard must have a UID field (use the contact id)
- Separate vCards with CRLF as per RFC 6350

### Log writer

`export_log(entries: list[MergeLogEntry], log_path: Path) -> None`
- Write merge_log.json as a JSON array
- Each entry: timestamp (ISO 8601), contact_a_id, contact_b_id, score, auto, result_contact (full dict)
- Pretty-print with indent=2

### Undo helper

`undo_last_merge(log_path: Path) -> MergeLogEntry | None`
- Reads the log, pops the last entry, rewrites the file
- Returns the popped entry so the caller can restore contact_a and contact_b
```

---

## Phase 7 — FastAPI backend + web UI

**Prompt to send to Copilot:**

```
Implement the FastAPI app in `contactflow/api/routes.py` and the single-page UI.

### API routes

POST /api/import
  - Body: multipart, field "files" (multiple .vcf uploads)
  - Parses, normalises, runs enrichment if configured, finds pairs
  - Returns: { contacts: [...], pairs: [...], stats: { total, auto_merged, pending_review } }
  - Stores state in a module-level dict keyed by session_id (uuid)

GET /api/review/{session_id}
  - Returns next DuplicatePair pending review (score in review zone)
  - Returns 204 if no more pairs pending

POST /api/review/{session_id}/decision
  - Body: { pair_id: str, action: "merge" | "keep_both" | "keep_a" | "keep_b" }
  - Applies the decision, updates session state

POST /api/export/{session_id}
  - Runs final export_vcf + export_log
  - Returns the .vcf file as a download (Content-Disposition: attachment)

GET /api/status/{session_id}
  - Returns current stats: total contacts, merges done, pending review count

### Web UI (index.html + app.js)

Single page with three views, toggled by JS (no framework needed):

**View 1 — Import**
- Drag-and-drop zone for .vcf files (multiple allowed)
- "Start" button → POST /api/import → shows progress, then transitions to View 2 or 3

**View 2 — Review duplicates**
- Two-column card layout showing contact_a and contact_b side by side
- Score badge (colour-coded: green ≥ 0.90, amber 0.65–0.89)
- For each field row: show value from A, value from B
- Action buttons: "Merge", "Keep both", "Keep A", "Keep B"
- Progress bar: X of Y pairs reviewed
- Skip button (defers to end of queue)

**View 3 — Export**
- Summary: total contacts before / after, merges auto / manual
- "Download .vcf" button → GET /api/export/{session_id}
- "View merge log" collapses a JSON viewer inline

### main.py

- CLI with two commands (use argparse):
  - `contactflow serve` → starts uvicorn on localhost:8743, opens browser automatically
  - `contactflow run --input a.vcf b.vcf --output clean.vcf` → headless mode, auto-merges only, no UI

On `serve`, open the browser with `webbrowser.open("http://localhost:8743")` after a 1-second delay.
```

---

## Phase 8 — Tests and CI

**Prompt to send to Copilot:**

```
Write pytest tests for the core modules. Use pytest fixtures and tmp_path.

### test_parser.py
- Test loading a single .vcf with 3 contacts
- Test loading two .vcf files that share a contact by UID (dedup)
- Test a malformed vCard (missing FN) does not crash, contact has empty full_name

### test_normaliser.py
- Test Spanish mobile (634123456) → +34634123456
- Test email with uppercase and spaces → lowercase stripped
- Test contact with empty name + empty phone + empty email is removed

### test_scorer.py
- Test identical contacts → score 1.0
- Test same phone different name → score >= 0.40
- Test completely different contacts → score < 0.65
- Test phone+email exact match override → score == 1.0

### test_merger.py
- Test merged contact has all unique phones from both
- Test transitive merge: A+B then B+C produces single contact with A+B+C fields
- Test undo_last_merge removes last log entry and returns it

### CI (.github/workflows/ci.yml)
- Trigger on push and pull_request to main
- Python 3.11
- Steps: pip install -e ".[dev]", ruff check, pytest --tb=short
- Add ruff and pytest as dev dependencies in pyproject.toml
```

---

## Copilot usage tips

- **Work phase by phase.** Complete and test each phase before moving to the next.
- **Open the relevant file** before sending a phase prompt so Copilot has context.
- Use `@workspace` in Copilot Chat to give it access to the full repo once scaffold exists.
- If Copilot generates a function differently than specified, add a comment `# TODO: adjust` and continue — fix in a follow-up prompt.
- For the UI phase, open `index.html` in the editor while chatting so Copilot inline completions activate.

---

## Quick start after generation

```bash
cd contactflow
pip install -e ".[dev]"
contactflow serve
# Browser opens at http://localhost:8743
# Drop your .vcf files and go
```

## LinkedIn enrichment setup

1. Go to LinkedIn → Settings → Data Privacy → Get a copy of your data
2. Request "Connections" only
3. Download `Connections.csv` (arrives in ~10 minutes)
4. Set `linkedin_csv_path` in `config.toml` to its absolute path
5. Re-run import — matching contacts get org/email filled in automatically
