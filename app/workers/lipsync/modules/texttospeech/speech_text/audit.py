"""Inventory every split KB file and show source-to-speech changes per risky line."""
import argparse
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import re
from . import normalize_for_speech


def inventory(directory, profile="hospital_zh_tw"):
    files = []
    for file in sorted(Path(directory).glob("KB-*.txt")):
        raw = file.read_bytes()
        text = raw.decode("utf-8-sig")
        rows = []
        for number, line in enumerate(text.splitlines(), 1):
            if not re.search(r"[A-Za-zＡ-Ｚａ-ｚ()（）\[\]【】{}<>［］｛｝〔〕〈〉《》「」『』]|\d:\d|\d-\d|分機\s*\d", line):
                continue
            result = normalize_for_speech(line, profile=profile)
            rows.append({"line": number, **asdict(result)})
        full = normalize_for_speech(text, profile=profile)
        files.append({"file":file.name, "sha256":hashlib.sha256(raw).hexdigest(),
                      "risk_lines":len(rows), "unknown_terms":full.unknown_terms, "rows":rows,
                      "spoken_has_latin":bool(re.search(r"[A-Za-zＡ-Ｚａ-ｚ]",full.spoken))})
    if not files:
        raise ValueError("No KB-*.txt files found")
    return {"profile":profile, "files_scanned":len(files), "files":files}


def write_reports(data, output):
    output = Path(output)
    output.mkdir(parents=True,exist_ok=True)
    (output / "kb-speech-audit.json").write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf-8")
    lines = ["# Split KB 朗讀風險逐檔盤點", "", f"設定檔：`{data['profile']}`。掃描檔案數：{data['files_scanned']}。",
             "", "涵蓋每個檔案的字母、樓層、代碼、括號、時間與電話格式。原文是文字顯示內容；朗讀稿只用於語音請求。",
             "", "網址、信箱及識別名採字母近似拼讀，不另造正式中文名稱。拼讀音質仍須實機校準。標題中的 KB 編號不朗讀，保留標題。",
             "", "| 檔案 | 風險行數 | 未收錄英文字詞 |", "|---|---:|---|"]
    for file in data["files"]:
        lines.append(f"| {file['file']} | {file['risk_lines']} | {'、'.join(file['unknown_terms']) or '無'} |")
    for file in data["files"]:
        lines += ["", "## " + file["file"], "", "原檔 SHA256：`"+file["sha256"]+"`。", ""]
        if not file["rows"]:
            lines.append("未發現本次規則涵蓋的格式風險；仍需實際聆聽一般中文發音。")
        for row in file["rows"]:
            lines += [f"第 {row['line']} 行：", "", "原文："+row["original"], "", "朗讀："+row["spoken"],
                      "", "規則："+"、".join(row["rules"]), ""]
    (output / "kb-speech-audit.md").write_text("\n".join(lines),encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--kb-dir", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--profile", default="hospital_zh_tw")
    args = parser.parse_args()
    result = inventory(args.kb_dir,args.profile)
    write_reports(result,args.output_dir)
    print(f"Audited {result['files_scanned']} files. Reports: {Path(args.output_dir).resolve()}")
