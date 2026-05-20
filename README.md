# ContactFlow

Local desktop tool (Windows + Linux) to normalise, deduplicate and merge vCard contacts.

## Features

- Reads one or more `.vcf` (vCard) files
- Normalises phones (E.164), emails (lowercase), and names
- Detects duplicates with a composite scoring engine (name + phone + email)
- Auto-merges high-confidence duplicates; prompts the user for medium-confidence ones
- Optional enrichment from a LinkedIn `Connections.csv` export
- Exports a single clean `.vcf` compatible with Android, iOS, Google Contacts and Outlook
- Keeps a `merge_log.json` with every change (reversible)

## Quick start

```bash
pip install -e ".[dev]"
contactflow serve          # opens browser at http://localhost:8743
```

## Headless mode

```bash
contactflow run --input a.vcf b.vcf --output clean.vcf
```

## LinkedIn enrichment

1. LinkedIn → Settings → Data Privacy → Get a copy of your data → Connections
2. Set `linkedin_csv_path` in `config.toml` to the absolute path of `Connections.csv`
3. Re-run import

## Configuration

Edit `config.toml`:

| Key | Default | Description |
|-----|---------|-------------|
| `scoring.auto_merge_threshold` | `0.90` | Pairs at or above this score are merged automatically |
| `scoring.review_threshold` | `0.65` | Pairs below this score are ignored |
| `enrichment.linkedin_csv_path` | `""` | Absolute path to LinkedIn export |
| `export.output_path` | `contacts_clean.vcf` | Output vCard file |
| `export.log_path` | `merge_log.json` | Merge audit log |

## Development

```bash
pip install -e ".[dev]"
ruff check .
pytest --tb=short
```
