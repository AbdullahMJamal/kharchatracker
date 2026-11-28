import argparse, json, time, urllib.request

parser = argparse.ArgumentParser()
parser.add_argument("--limit", type=int, default=100)
args = parser.parse_args()

with open("colab_upload_v2/eval.jsonl", "r", encoding="utf-8") as f:
    rows = [json.loads(line) for line in f if line.strip()][: args.limit]

json_ok = amt_ok = type_ok = cat_ok = est_ok = total_items = 0
latencies = []

for idx, r in enumerate(rows, 1):
    sys_msg = r["messages"][0]["content"]
    usr_msg = r["messages"][1]["content"]
    ref_txs = json.loads(r["messages"][2]["content"])["transactions"]
    total_items += len(ref_txs)

    payload = json.dumps({
        "model": "kharchatracker",
        "stream": False,
        "think": False,
        "options": {"temperature": 0.0, "num_ctx": 2048},
        "messages": [
            {"role": "system", "content": sys_msg},
            {"role": "user", "content": usr_msg}
        ]
    }).encode("utf-8")

    t0 = time.monotonic()
    req = urllib.request.Request(
        "http://localhost:11434/api/chat",
        data=payload,
        headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=180) as resp:
        out_txt = json.loads(resp.read().decode("utf-8"))["message"]["content"].strip()

    elapsed_ms = (time.monotonic() - t0) * 1000
    latencies.append(elapsed_ms)

    cleaned = out_txt
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.startswith("json"):
            cleaned = cleaned[4:].strip()

    try:
        pred_txs = json.loads(cleaned).get("transactions", [])
        json_ok += 1
    except Exception:
        pred_txs = []

    for ref, pred in zip(ref_txs, pred_txs):
        if float(pred.get("amount", -1)) == float(ref["amount"]): amt_ok += 1
        if pred.get("type") == ref["type"]: type_ok += 1
        if pred.get("category") == ref["category"]: cat_ok += 1
        if bool(pred.get("is_estimated")) == bool(ref["is_estimated"]): est_ok += 1

    if idx % 10 == 0 or idx == 1:
        print(f"[{idx}/{len(rows)}] last={elapsed_ms:.0f}ms json_ok={json_ok}/{idx}")

    summary = {
        "completed_prompts": idx,
        "total_prompts": len(rows),
        "eval_transactions": total_items,
        "valid_json_pct": round(100 * json_ok / idx, 1),
        "amount_acc_pct": round(100 * amt_ok / max(total_items, 1), 1),
        "type_acc_pct": round(100 * type_ok / max(total_items, 1), 1),
        "category_acc_pct": round(100 * cat_ok / max(total_items, 1), 1),
        "is_estimated_acc_pct": round(100 * est_ok / max(total_items, 1), 1),
        "median_latency_ms": round(sorted(latencies)[len(latencies) // 2], 1)
    }
    with open("local_gguf_benchmark.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

print("\nFinal Benchmark Summary:")
print(json.dumps(summary, indent=2))
