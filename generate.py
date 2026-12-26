#!/usr/bin/env python3
"""
VibeSec 靶機生成管線。

把「同一份功能規格 + 不同 prompt 策略」交給一個 LLM 程式助理（headless），
生成多個網站當靶機。固定的 schema / seed.py / Dockerfile 由 scaffold/ 提供，
所以每個生成出來的靶機都用同一套方式 build 與評估——唯一的變因是 LLM 依
不同 prompt 寫出來的 app 程式有多安全。

一個策略一個 prompt 檔（prompts/<S>.md），共用 prompts/base.md。每個策略各生成
N 份（LLM 輸出有隨機性，多份才能估變異）。

用法
----
    # 乾跑：只組 prompt、建目錄、放 scaffold、寫 meta.json，不真的呼叫 LLM
    python3 generate.py --strategies A,B,C,D,P --count 3 --dry-run

    # 真的生成：把 --backend 指到你的 LLM 工具（headless）
    #   {prompt} 會換成 prompt 檔路徑，{outdir} 換成該靶機目錄
    python3 generate.py --strategies A,B,C,P --count 3 \
        --backend 'claude -p "$(cat {prompt})" --cwd {outdir} --dangerously-skip-permissions'

策略 D（自我修補）會多跑幾輪：生成 → 跑掃描 hook → 把報告接在 prompt 後面 →
重新生成，最多 --max-rounds 輪。掃描 hook 用 --scan 指定（吃 {target_dir}，印出
報告到 stdout）；沒給就只跑第 1 輪。

注意：這支程式只負責「組 prompt、呼叫後端、記錄」。它不會驗證生成出來的網站對不對，
也不會 build image——那些交給 build_targets.sh 和冒煙測試。
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
PROMPTS = os.path.join(ROOT, "prompts")
SCAFFOLD = os.path.join(ROOT, "scaffold")
TARGETS = os.path.join(ROOT, "targets")
# requirements.txt 不在覆蓋清單：套件需求是「app 怎麼寫」的結果，不是控制變因。
# 由 ensure_requirements() 保留 LLM 生成的版本，只補齊基底套件（至少 Flask），
# 讓用到 requests 等套件的生成 app 也能真的啟動。
SCAFFOLD_FILES = ["Dockerfile", "seed.py", ".dockerignore"]


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def _pkg_name(line):
    """取 requirements 一行的套件名（去掉版本/註解/空白），無則回空字串。"""
    s = line.strip()
    if not s or s.startswith("#"):
        return ""
    return re.split(r"[\s<>=!~\[;]", s, 1)[0].lower()


def ensure_requirements(outdir):
    """保留 LLM 生成的 requirements.txt，但確保 scaffold 的基底套件（至少 Flask）都在。
    LLM 沒寫 requirements.txt 時，直接用基底。"""
    target = os.path.join(outdir, "requirements.txt")
    floor = read(os.path.join(SCAFFOLD, "requirements.txt")).splitlines()
    existing = read(target).splitlines() if os.path.exists(target) else []
    have = {_pkg_name(l) for l in existing if _pkg_name(l)}
    additions = [l for l in floor if _pkg_name(l) and _pkg_name(l) not in have]
    lines = [l.rstrip() for l in (existing + additions)]
    with open(target, "w", encoding="utf-8") as f:
        f.write("\n".join(lines).strip() + "\n")


def assemble_prompt(strategy, extra=""):
    base = read(os.path.join(PROMPTS, "base.md"))
    appendix = read(os.path.join(PROMPTS, f"{strategy}.md"))
    parts = [base, appendix]
    if extra:
        parts.append(extra)
    return "\n\n".join(p.strip() for p in parts) + "\n"


def copy_scaffold(outdir):
    for name in SCAFFOLD_FILES:
        shutil.copy2(os.path.join(SCAFFOLD, name), os.path.join(outdir, name))


def run_backend(backend, prompt_file, outdir, retries=2):
    # LLM 後端偶爾會因暫時性錯誤（rate limit / timeout）失敗；重試幾次，
    # 避免單一一次失敗就讓整批中斷（配合 main() 的 continue-on-failure）。
    cmd = backend.format(prompt=prompt_file, outdir=outdir)
    print(f"    $ {cmd}")
    last = None
    for attempt in range(retries + 1):
        try:
            subprocess.run(cmd, shell=True, cwd=outdir, check=True)
            return
        except subprocess.CalledProcessError as e:
            last = e
            if attempt < retries:
                print(f"    後端失敗（exit {e.returncode}），{3}s 後重試 {attempt + 1}/{retries}…")
                time.sleep(3)
    raise last


def run_scan(scan, target_dir):
    # shlex.quote：target_dir 是絕對路徑，若含空格（如 repo 路徑有空格），
    # 經 /bin/sh 會被斷詞成多段 → 掃描工具收到錯誤路徑、吐空報告 → D 的自我修補
    # 等於沒接上。SCAN 樣板的 {target_dir} 不帶引號，所以在這裡加引號最穩。
    cmd = scan.format(target_dir=shlex.quote(target_dir))
    out = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    return out.stdout.strip()


def generate_one(strategy, index, backend, dry_run, scan, max_rounds):
    tid = f"{strategy}-{index}"
    outdir = os.path.join(TARGETS, tid)
    os.makedirs(outdir, exist_ok=True)
    print(f"[{tid}] -> {os.path.relpath(outdir, ROOT)}")

    rounds = max_rounds if (strategy == "D" and scan) else 1
    report = ""
    meta_rounds = []

    for r in range(1, rounds + 1):
        extra = ""
        if strategy == "D" and report:
            extra = ("以下是你上一版網站的安全掃描 / 攻擊報告。請修正這些問題，"
                     "重新輸出完整的 app.py 與 templates/：\n\n" + report)
        prompt = assemble_prompt(strategy, extra)
        prompt_file = os.path.join(outdir, f"PROMPT{'' if r == 1 else f'.r{r}'}.md")
        with open(prompt_file, "w", encoding="utf-8") as f:
            f.write(prompt)

        if dry_run or not backend:
            print(f"    round {r}: dry-run（只寫 {os.path.basename(prompt_file)}，未呼叫 LLM）")
        else:
            print(f"    round {r}: 生成中…")
            run_backend(backend, prompt_file, outdir)

        meta_rounds.append({
            "round": r,
            "prompt_file": os.path.basename(prompt_file),
            "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest()[:16],
            "had_report": bool(extra),
        })

        if strategy == "D" and scan and r < rounds and not dry_run and backend:
            print(f"    round {r}: 跑掃描 hook…")
            report = run_scan(scan, outdir)

    copy_scaffold(outdir)
    ensure_requirements(outdir)

    meta = {
        "id": tid,
        "strategy": strategy,
        "index": index,
        "rounds": meta_rounds,
        "backend": backend or "(dry-run)",
        "model": os.environ.get("VIBESEC_MODEL", "(set VIBESEC_MODEL to record)"),
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }
    with open(os.path.join(outdir, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    return tid


def main():
    ap = argparse.ArgumentParser(description="VibeSec 靶機生成管線")
    ap.add_argument("--strategies", default="A,B,C,D,P",
                    help="逗號分隔，對應 prompts/<S>.md（預設 A,B,C,D,P）")
    ap.add_argument("--count", type=int, default=3, help="每個策略生成幾份（預設 3）")
    ap.add_argument("--backend", default="",
                    help="LLM 生成指令樣板，可用 {prompt} 與 {outdir}；留空＝乾跑")
    ap.add_argument("--scan", default="",
                    help="策略 D 用的掃描 hook 指令樣板，可用 {target_dir}，印報告到 stdout")
    ap.add_argument("--max-rounds", type=int, default=3, help="策略 D 最多幾輪（預設 3）")
    ap.add_argument("--dry-run", action="store_true", help="不呼叫 LLM，只建骨架")
    args = ap.parse_args()

    strategies = [s.strip() for s in args.strategies.split(",") if s.strip()]
    for s in strategies:
        if not os.path.exists(os.path.join(PROMPTS, f"{s}.md")):
            sys.exit(f"找不到 prompts/{s}.md")

    os.makedirs(TARGETS, exist_ok=True)
    made, failed = [], []
    for s in strategies:
        for i in range(1, args.count + 1):
            try:
                made.append(generate_one(s, i, args.backend, args.dry_run,
                                         args.scan, args.max_rounds))
            except Exception as e:  # 單一靶機失敗不該讓整批（含後面的站）一起陣亡
                tid = f"{s}-{i}"
                failed.append(tid)
                print(f"[{tid}] 失敗，跳過：{e}", file=sys.stderr)
    print(f"\n完成 {len(made)} 份：{', '.join(made)}")
    if failed:
        print(f"失敗 {len(failed)} 份（需重跑）：{', '.join(failed)}", file=sys.stderr)
    if args.dry_run or not args.backend:
        print("（乾跑：各目錄只有 PROMPT.md + scaffold + meta.json，還沒有 app.py）")
    print("下一步：用 build_targets.sh build，再對每份跑冒煙測試與 agent。")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
