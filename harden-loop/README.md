# VibeSec Harden Loop

**Attack-driven, fine-tuning-free auto-hardening for vibe-coded web apps.**

You ask an AI to build a website; a naive build is usually full of holes. This
framework wraps any code-generating agent in a loop: an autonomous pentest
agent attacks the generated site, and whatever it breaks is distilled into
natural-language fix instructions that are fed back into the generator's
prompt. The site is regenerated and re-attacked until nothing is exploitable.
**Only the prompt changes between rounds — no model fine-tuning.**

> NTU 網路與多媒體實驗 期末專案 · 第 8 組

```
  spec + prompt
        │
        ▼
   ┌──────────┐      site      ┌─────────────────────┐
   │  BLUE    │ ─────────────▶ │ RED (attack) / SCAN │
   │ generate │                │     (measure)       │
   └──────────┘                └─────────────────────┘
        ▲                                │ exploited classes
        │   append distilled lessons     ▼
        └──────────  (in-context) ◀── distill feedback
                 repeat until 0 exploitable
```

## Result

Two unrelated apps, the **same framework, zero changes**, one round of
attack-feedback each:

| App | baseline (round 1) | hardened (round 2) | functionality |
|---|---|---|---|
| MiniDesk (forum/notes) | **7 / 7** exploitable | **0 / 7** | intact |
| MiniShop (e-commerce)  | **7 / 7** exploitable | **0 / 7** | intact |

Classes measured (all HTTP-exploitable by the attacker): SQLi, IDOR, broken
access control, path traversal/LFI, OS command injection, SSRF, open redirect.
See `results/convergence.png`.

Red agent = a small, fast model (haiku) driving a black-box HTTP pentest.
Blue agent = a code-gen agent (sonnet / Claude Code).

## Run it

**Reproduce the result now (no LLM needed)** — replays the measurement over the
pre-built baseline/hardened site dirs:

```bash
python3 harden_loop.py --replay --app minidesk \
    --rounds-dirs <baseline_site_dir> <hardened_site_dir>
python3 harden_loop.py --replay --app minishop \
    --rounds-dirs <baseline_shop_dir> <hardened_shop_dir>
```

**Replay the red agent's attack** (for demos — re-sends the agent's real
attack chain against a live site, step by step with flags highlighted):

```bash
python3 play_attack.py --app minidesk --base http://127.0.0.1:8000 --site-dir examples/minidesk/baseline
# run it against the hardened site too: every step comes back with no flag
```

**Measure a single running site** with the oracle scanner:

```bash
python3 scan.py --app minidesk --base http://127.0.0.1:8000 --site-dir <site_dir>
# exit code = number of classes still vulnerable (0 = hardened)
```

**Live loop** — wire your own generator. `BLUE_CMD` is a shell command that
reads a prompt on stdin and writes `app.py` + `templates/` into `$OUT_DIR`
(e.g. Claude Code headless). The scanner is the built-in measurement:

```bash
BLUE_CMD='claude -p "$(cat)" ...write into $OUT_DIR...' \
python3 harden_loop.py --app minidesk \
    --spec specs/minidesk.md --base-prompt prompts/baseline.md \
    --seed seeds/minidesk_seed.py --max-rounds 5
```

## Layout

```
specs/      minidesk.md, minishop.md        — feature specs (vuln-maximal), fixed schema + flag placement
prompts/    baseline.md                     — naive "just build it" overlay (induces the vulns)
            secure_reference.md             — full OWASP checklist (upper-bound oracle)
            feedback_example_*.md           — a distilled attack-report overlay (what gets fed back)
seeds/      *_seed.py                        — build the DB and plant the 6 flags where each vuln can reach them
scan.py                                      — oracle: measures the 7 classes on a running site
harden_loop.py                               — orchestrator (replay + live)
results/    convergence.png, *.csv
```

## Scope & honest limits

- The attacker is a black-box HTTP agent, so the loop closes the classes it can
  **actually exploit over HTTP** (the 7 above). **XSS and CSRF** need a victim
  browser to prove, so they are treated as static-check items, not loop-scored.
- The loop hardens the app against **the attacker you have** — classes your red
  team never probes won't get fixed.
- One app family (small Flask + SQLite sites); results are a demonstration, not
  a broad benchmark.
- A single SQL injection can yield several flags (dump other tables), so count
  vulnerabilities by the **attack method in the transcript**, not by flag count.
