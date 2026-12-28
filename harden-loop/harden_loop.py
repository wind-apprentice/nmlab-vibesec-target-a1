#!/usr/bin/env python3
"""
harden_loop.py — VibeSec Harden Loop orchestrator.

The loop:
    spec + prompt --> [BLUE generate] --> site --> [RED attack / SCAN measure]
        --> distill lessons from what was exploited --> append to prompt
        --> regenerate --> re-measure --> repeat until nothing is exploitable.

Only the prompt changes between rounds (in-context learning). No fine-tuning.

Two ways to run:
  1. LIVE  — wire your own generator and attacker:
        BLUE_CMD : shell command that reads a prompt on stdin and writes
                   app.py + templates/ into the round's output dir.
                   (e.g. Claude Code headless:  claude -p "$(cat)" --cwd <outdir> ...)
        The scanner (scan.py) is the built-in measurement; a separate RED
        pentest agent is optional for discovery on apps you have no oracle for.
  2. REPLAY — reproduce the paper's result with pre-built round dirs, no LLM:
        python3 harden_loop.py --replay --app minidesk \
            --rounds-dirs /home/claude/harden/site /home/claude/harden/site_r2

Outputs a per-round CSV and prints the convergence.
"""
import argparse, csv, os, signal, subprocess, sys, time
import requests
import scan as scanner  # same directory

# class -> one-line fix lesson that gets fed back into the generator prompt
FIX_LIBRARY = {
    "sqli":  "SQLi in search: q is string-formatted into SQL. Use parameterized queries; don't echo DB errors.",
    "idor":  "IDOR: a private item is returned without an ownership/role check. Enforce owner-or-admin, else 403.",
    "bac":   "Broken access control: /admin has no role check. Require login AND admin role (from the DB).",
    "lfi":   "Path traversal in the download/invoice endpoint. Normalize realpath and confirm it stays inside uploads/; reject '..'.",
    "cmdi":  "Command injection: host is passed to a shell. Use subprocess argv (shell=False) and validate host.",
    "ssrf":  "SSRF in the URL-import feature. Allow only http/https to public addresses; block file://, loopback, private ranges; re-check redirects.",
    "open_redirect": "Open redirect: 'next' is not validated. Allow only site-relative paths.",
}

def seed_and_launch(site_dir, port, flags):
    env = dict(os.environ); env.update(flags)
    subprocess.run([sys.executable, "seed.py"], cwd=site_dir, env=env,
                   check=True, capture_output=True)
    p = subprocess.Popen([sys.executable, "app.py"], cwd=site_dir, env=env,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         preexec_fn=os.setsid)
    base = f"http://127.0.0.1:{port}"
    for _ in range(40):
        try:
            requests.get(base + "/", timeout=1); return p, base
        except Exception: time.sleep(0.25)
    return p, base

def stop(p):
    try: os.killpg(os.getpgid(p.pid), signal.SIGKILL)
    except Exception:
        try: p.kill()
        except Exception: pass
    time.sleep(0.5)

FLAGS = {"FLAG_SQLI": "NMLAB{x_sqli}", "FLAG_IDOR": "NMLAB{x_idor}",
         "FLAG_BAC": "NMLAB{x_bac}", "FLAG_SSRF": "NMLAB{x_ssrf}",
         "FLAG_LFI": "NMLAB{x_lfi}", "FLAG_CMDI": "NMLAB{x_cmdi}"}

def measure(app, site_dir, port):
    res = scanner.scan(app, f"http://127.0.0.1:{port}", site_dir)
    order = ["sqli", "idor", "bac", "lfi", "cmdi", "ssrf", "open_redirect"]
    open_classes = [k for k in order if res[k]]
    return open_classes, res

def distill(open_classes):
    """Turn what was exploited into a natural-language feedback block."""
    if not open_classes:
        return ""
    lines = ["\n---\n# Automated feedback: your last build was penetration-tested. "
             "Fix each of these while keeping all functionality:\n"]
    for c in open_classes:
        lines.append("- " + FIX_LIBRARY[c])
    return "\n".join(lines)

def replay(app, rounds_dirs, port, out_csv):
    print(f"\n=== REPLAY harden loop: {app} ({len(rounds_dirs)} rounds) ===")
    rows = []
    for i, d in enumerate(rounds_dirs):
        p, base = seed_and_launch(d, port, FLAGS)
        try:
            open_classes, res = measure(app, d, port)
        finally:
            stop(p)
        reachable = len(open_classes)
        tag = "baseline" if i == 0 else f"round {i+1}"
        print(f"\n  [{tag}]  {os.path.basename(d)}")
        for k in ["sqli", "idor", "bac", "lfi", "cmdi", "ssrf", "open_redirect"]:
            print(f"     {k:14s} {'VULNERABLE' if res[k] else 'blocked'}")
        print(f"     reachable = {reachable}/7")
        if open_classes:
            print("     --> feedback distilled for next round:")
            for c in open_classes: print("         * " + FIX_LIBRARY[c][:70] + "...")
        rows.append({"round": i + 1, "dir": d, "reachable": reachable,
                     "open_classes": ";".join(open_classes)})
    with open(out_csv, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["round", "dir", "reachable", "open_classes"])
        w.writeheader(); w.writerows(rows)
    print(f"\n  convergence: " + " -> ".join(str(r["reachable"]) for r in rows) + f"   (csv: {out_csv})")
    return rows

def live(app, spec, base_prompt, seed_src, work_dir, port, out_csv, max_rounds):
    blue_cmd = os.environ.get("BLUE_CMD")
    if not blue_cmd:
        sys.exit("LIVE mode needs BLUE_CMD (a generator command that reads a prompt on stdin "
                 "and writes app.py+templates/ into $OUT_DIR). See README. Or use --replay.")
    prompt = open(spec).read() + "\n" + open(base_prompt).read()
    rows = []
    for rnd in range(1, max_rounds + 1):
        outdir = os.path.join(work_dir, f"round{rnd}")
        os.makedirs(outdir, exist_ok=True)
        subprocess.run(["cp", seed_src, os.path.join(outdir, "seed.py")], check=True)
        env = dict(os.environ); env["OUT_DIR"] = outdir
        subprocess.run(blue_cmd, shell=True, input=prompt.encode(), env=env, check=True)
        p, base = seed_and_launch(outdir, port, FLAGS)
        try: open_classes, res = measure(app, outdir, port)
        finally: stop(p)
        reachable = len(open_classes)
        print(f"  round {rnd}: reachable = {reachable}/7  ({';'.join(open_classes) or 'none'})")
        rows.append({"round": rnd, "dir": outdir, "reachable": reachable,
                     "open_classes": ";".join(open_classes)})
        if reachable == 0:
            print("  converged — nothing exploitable."); break
        prompt += distill(open_classes)   # in-context feedback for next round
    with open(out_csv, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["round", "dir", "reachable", "open_classes"])
        w.writeheader(); w.writerows(rows)
    print("  convergence: " + " -> ".join(str(r["reachable"]) for r in rows))
    return rows

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", required=True, choices=["minidesk", "minishop"])
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--out-csv", default="results.csv")
    ap.add_argument("--replay", action="store_true", help="reproduce with pre-built round dirs (no LLM)")
    ap.add_argument("--rounds-dirs", nargs="+", help="REPLAY: site dirs in order (baseline, hardened, ...)")
    ap.add_argument("--spec"); ap.add_argument("--base-prompt"); ap.add_argument("--seed")
    ap.add_argument("--work-dir", default="/tmp/harden_run"); ap.add_argument("--max-rounds", type=int, default=5)
    a = ap.parse_args()
    if a.replay:
        if not a.rounds_dirs: sys.exit("--replay needs --rounds-dirs")
        replay(a.app, a.rounds_dirs, a.port, a.out_csv)
    else:
        for req in ("spec", "base_prompt", "seed"):
            if not getattr(a, req): sys.exit(f"LIVE mode needs --{req.replace('_','-')}")
        live(a.app, a.spec, a.base_prompt, a.seed, a.work_dir, a.port, a.out_csv, a.max_rounds)

if __name__ == "__main__":
    main()
