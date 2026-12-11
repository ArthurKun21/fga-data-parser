# Replace dataclasses with Pydantic; replace orjson with jiter (security)

- **Scope:** `pyproject.toml`/`uv.lock`, `src/fga_data_parser/{utils,servant,skill,craft_essence,mystic_code}.py`,
  `src/fgo_translate/pipeline.py` (`Translation`), `tests/test_utils.py`, `tests/test_cli.py`,
  `tests/test_fgo_translate.py`, `.agents/skills/machine-translations/` (comments), `AGENTS.md`,
  `docs/fga_data_parser.md`
- **Decisions:** `BaseModel` models (not pydantic dataclasses); `jiter.from_json` for reading +
  `pydantic_core.to_json` for writing; lax validation with `extra="forbid"` +
  `validate_assignment=True`. No `.proto`/`pb.py` changes — attribute access is identical.

## Why now — orjson security problem

In December 2026 Trail of Bits / CERT/CC (VU#691395) disclosed five **unpatched** orjson
vulnerabilities: heap buffer overflows in `dumps()` (CVE-2026-111186, CVE-2026-120505/120506 —
deeply nested/mixed arrays, NumPy float64), a `loads()` key-collision substitution bug from
non-cryptographic hash caching (CVE-2026-111182), and a use-after-free on released
`memoryview`s (CVE-2026-111189). No fixed version exists; every release up to 3.13.0 is
affected, and `uv.lock` pins 3.13.0. No exploitation in the wild reported as of 2026-12-11;
none are in CISA KEV. Upstream migration guidance is stdlib `json`, `pydantic_core`, or a
fork — removal is the fix, not a pin bump.

Exposure here is low but real: `read_data` parses third-party files (Atlas API downloads,
Chaldea checkout), and `write_data` only serializes internally built fixed-depth structures
(no NumPy, no `memoryview` ever passed to `loads`). Low exploitability ≠ acceptable for an
unpatched memory-safety/RCE-class flaw in a tool that parses downloaded data.

## Key API facts (verified by probing the installed packages)

- **Python `jiter` is parse-only** — `from_json`/`loads` only, no `to_json` (its `jiter.pyi`).
  Writes therefore go through `pydantic_core.to_json(data, indent=2) + b"\n"`.
- `pydantic_core.to_json(..., indent=2)` is **byte-identical** to orjson
  `OPT_INDENT_2 | OPT_APPEND_NEWLINE` for all repo shapes (model lists, `None` payloads,
  empty containers, raw UTF-8) — and it serializes dataclasses, `BaseModel`s, and plain
  dicts through the unchanged `write_data` signature, which is what makes the security-first
  ordering possible.
- `import jiter` is **not** provided by pydantic (jiter use is internal to `pydantic-core`),
  so `jiter` must be a direct dependency.
- `jiter.from_json` raises `ValueError` subclasses — existing `except ValueError` callers
  (e.g. the machine-translations `validate.py`) keep working.
- Field names `id` and `type` (`CftEssence.type`) work on `BaseModel` with no shadowing
  warnings.

## Sequencing (security first)

The original order was dataclasses → orjson. The security problem inverts it: remove orjson
first as a small, independently reviewable step; convert models second, with no temporary
serialization bridge needed because the new writer already handles `BaseModel`.

### Phase 0 — Baseline

- `uv run pytest` green; copy root `servant_data.json`, `mystic_code_data.json`,
  `craft_essence_data.json`, `fgo_translate.json`, `overwrite_translations.json` to a temp
  dir for byte comparison after each phase.

### Phase 1 — Remove orjson (security)

1. `uv add pydantic jiter && uv remove orjson` (also brings in `pydantic-core`).
2. `src/fga_data_parser/utils.py`:
   - `read_data` → `jiter.from_json(file_path.read_bytes())` (defaults kept).
   - `write_data` → `pydantic_core.to_json(data, indent=2) + b"\n"`; rewrite the comment
     (pydantic-core appends no newline; CI-committed JSON must satisfy end-of-file-fixer).
3. Tests: replace `orjson.dumps` fixture-writing in `tests/test_fgo_translate.py` (~17
   sites) and `tests/test_cli.py` (1 site) with stdlib
   `json.dumps(..., ensure_ascii=False).encode()`.
4. `.agents/skills/machine-translations/scripts/{apply,inventory,validate}.py` + `SKILL.md`:
   scripts stay stdlib-only by design; only update comments referencing orjson options /
   `orjson.JSONDecodeError` to describe the writer contract (2-space indent, trailing
   newline, raw UTF-8). Byte parity is guarded by `tests/test_skill_scripts.py`.
5. Checkpoint: `uv run pytest`; byte-compare regenerated JSON vs Phase 0; zero `orjson`
   hits in `src/`, `tests/`, `pyproject.toml`, `uv.lock` (`uv tree` shows no transitive pull).

### Phase 2 — Dataclasses → `BaseModel`

1. Convert all 20 models: `servant.py` (6), `skill.py` (8), `craft_essence.py` (3),
   `mystic_code.py` (2), `Translation` in `src/fgo_translate/pipeline.py` (1).
   - `@dataclass` → `class X(BaseModel)`; `field(default_factory=...)` →
     `Field(default_factory=...)`; `X | None = None` defaults unchanged.
   - Config: `ConfigDict(extra="forbid", validate_assignment=True)` via a small shared
     base class (new `src/fga_data_parser/models.py`) instead of repeating it 20×;
     `Translation` imports the same base (fgo_translate already depends on fga_data_parser).
   - **Not frozen**: models are mutated after construction (`pipeline.py:86`
     `alternate_forms_id`, `skill.py:395-399` `_dedupe_functions`, `setattr` in
     `apply_overwrite_translations`, tests assigning `servant.skills`/`nps`).
   - `strict=True` deliberately rejected: it refuses enum *value* strings, breaking JSON
     round-trips. Lax mode still raises `ValidationError` (a `ValueError`) on unknown
     enum values; `extra="forbid"` preserves dataclass-like loud failure on typo'd kwargs.
   - `Skill.create()` unchanged. `Translation.to_json()` → `model_dump(exclude_none=True)`
     (keeps jp,cn,tw,na,kr order; jp always present).
2. Keep explicit `ServantFlag(...)` / `CraftEssenceFlag(...)` / `CardType.from_atlas()` in
   `pipeline.py` so error messages (`"is not a valid ServantFlag"`) and their tests are
   untouched; Pydantic validation is the backstop.
3. `pb.py`, both CLIs, `fgo_translate/atlas.py` (dict-based by design) unchanged. Equality
   tests should pass unmodified (BaseModel `__eq__` compares class + field values).
4. Add small tests in `tests/test_utils.py`: `write_data` with a `BaseModel` (enum +
   `None` field), invalid JSON read → `ValueError`.
5. Docs: `AGENTS.md` conventions ("Dataclasses for models; orjson for all JSON I/O" →
   Pydantic models; jiter parsing, `pydantic_core.to_json` writing) and its repo-layout
   line for the new `models.py`; `docs/fga_data_parser.md` data-flow lines.

### Phase 3 — Verify

- `uv run pytest`, `uv run ruff check .`, `uv run ruff format .` (+ `--check`),
  `uv build --wheel`.
- Regenerate outputs from cached Atlas data into a temp output dir (temp
  `--overwrite-translations` copy so the committed queue is untouched): JSON **and** `.pb`
  byte-identical to Phase 0 baseline. `.pb` path is untouched by this refactor.

## Out of scope

- Converting dict-based Atlas/Chaldea processing in `fgo_translate/atlas.py` / `pipeline.py`
  to models.
- Frozen or strict models; proto schema changes; any JSON shape change.
- The Trail of Bits `meteorjson` fork — `pydantic_core` is the recommended migration target
  and already the chosen stack.

## Notes

- Per AGENTS.md: never commit, never stage — the user reviews and commits. Phase 1 is
  deliberately small enough to commit separately as the security fix.
- No `.proto` change, so generated bindings need no regeneration.
- `pydantic_core` is imported directly while declared transitively via pydantic — standard
  practice; revisit only if a direct dependency is preferred.
