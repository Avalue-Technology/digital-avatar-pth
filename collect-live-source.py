#!/usr/bin/env python3
"""Export the current Ubuntu Digital Avatar source and scenario documents for review."""

import argparse
from contextlib import closing
from datetime import datetime
import hashlib
import io
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import subprocess
import tarfile
import urllib.request


APP_PATH = "edge-developer-kit-reference-scripts-main/samples/ai/edge-ai-demo-studio"
SCENARIOS = {
    "hotel_en": "Hotel-en-v1",
    "hotel_zh_cn": "Hotel-zh-CN-v1",
    "hospital_en": "Hospital-en-v1",
    "hospital_zh_tw": "MSSH-KB-v4-split",
    "train_station_en": "Train-Station-en-v1.1",
    "train_station_zh_cn": "Train-Station-zh-CN-v1.1",
}
SOURCE_EXTS = set("""
    .bat .c .cc .cfg .cmake .conf .cpp .css .csv .gitattributes .gitignore .h
    .hpp .htm .html .ini .js .json .jsonc .jsx .lock .md .mdx .mjs .cjs .mk
    .patch .ps1 .py .rst .scss .sh .sql .srt .svg .toml .ts .tsx .txt .vue
    .webmanifest .xml .yaml .yml
""".split())
SOURCE_NAMES = {
    ".dockerignore", ".env.example", ".python-version", ".npmignore",
    "CMakeLists.txt", "Dockerfile", "LICENSE", "Makefile", "NOTICE", "VERSION",
}
SKIP_DIRS = {
    ".git", ".next", ".pytest_cache", ".cache", ".mypy_cache", ".codex-backups",
    ".ssh", ".aws", ".gnupg", ".config", ".npm", ".huggingface", "faissdb",
    ".venv", "venv", "node_modules", "thirdparty", "__pycache__",
    "backups", "cache", "model_cache", "modelcache", "checkpoints",
}
SKIP_TREES = {
    "workers/vectordb/data", "workers/lipsync/data/avatars",
    "workers/lipsync/tmp", "frontend/.next", "electron/dist", "models",
    "logs", "workers/engine/multiserve/logs", "workers/vectordb/logs", "electron/logs",
}
KB_EXTS = {".txt", ".md", ".csv", ".json", ".html", ".docx", ".pdf", ".xlsx"}
MAX_BYTES = 10 * 1024 * 1024
SECRET_KEY = re.compile(
    r"password|secret|credential|api[_-]?key|access[_-]?token|refresh[_-]?token|"
    r"auth[_-]?token|cookie|authorization|private[_-]?key|^token$|^headers$",
    re.IGNORECASE,
)
SECRET_MARKER = re.compile(
    rb"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----|"
    rb"\b(?:hf_[A-Za-z0-9]{24,}|ghp_[A-Za-z0-9]{30,}|"
    rb"github_pat_[A-Za-z0-9_]{30,}|AKIA[A-Z0-9]{16})\b|"
    rb"(?m:^\s*(?:export\s+)?KEYRING_PASSWORD\s*=)"
)
MODEL_FLAGS = {
    "--model", "--model-id", "--model_id", "--stt-model-id", "--tts-model-id",
    "--llm-model-id", "--embedding-model-id", "--rerank-model-id",
    "--model-name", "--model-repo", "--device", "--stt-device", "--tts-device",
    "--llm-device", "--lipsync-device", "--wake-word-model", "--backend",
    "--model-path", "--model_path", "--config", "--config-file", "--wake_word_models",
}
AVATAR_SERVICES = {
    "text-generation", "embeddings", "rerank", "vectordb", "speech-to-text",
    "text-to-speech", "lipsync", "wake-word-detection",
}


def public_value(value):
    if isinstance(value, dict):
        return {
            key: public_value(item)
            for key, item in value.items()
            if not SECRET_KEY.search(key)
        }
    if isinstance(value, list):
        return [public_value(item) for item in value]
    if isinstance(value, str):
        # Strip URL userinfo, query strings and fragments while preserving model URLs.
        value = re.sub(r"(https?://)[^\s/@]+@", r"\1", value)
        value = re.sub(r"(https?://[^\s?#]+)[?#][^\s]*", r"\1", value)
    return value


def restricted_path(root, path):
    if not path.resolve(strict=True).is_relative_to(root.resolve()):
        raise ValueError(f"path resolves outside allowed directory: {path.name}")
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"expected an ordinary file: {path.name}")
    return path


def default_literal(script, variable, environment):
    expression = (
        r'^\s*(?:export\s+)?' + re.escape(variable)
        + r'="\$\{' + re.escape(environment) + r':-([^"\r\n]+)\}"\s*(?:#.*)?$'
    )
    matches = re.findall(expression, script, re.MULTILINE)
    if len(matches) != 1:
        raise ValueError(f"could not read {variable} default from launcher")
    return matches[0]


def read_kb_rows(data):
    db = restricted_path(data, data / "database.db")
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as connection:
        return connection.execute("SELECT id, name FROM knowledgebase ORDER BY id").fetchall()


def capture_runtime(home, app):
    runtime = {}
    # Fetch only local service model metadata. Do not follow redirects or use proxies.
    class LocalRequest(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            return None

    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), LocalRequest)
    try:
        with opener.open("http://127.0.0.1:8080/api/services", timeout=3) as response:
            services = json.loads(response.read(4 * 1024 * 1024))
        runtime["live_models"] = {
            service_type: {
                slot: {
                    key: value for key, value in model.items()
                    if key in {"name", "source", "quant", "device", "backend", "type"}
                    and isinstance(value, str)
                }
                for slot, model in row["models"].items() if isinstance(model, dict)
            }
            for row in services if isinstance(row, dict)
            and isinstance(service_type := row.get("type"), str)
            and service_type in AVATAR_SERVICES and isinstance(row.get("models"), dict)
        }
    except (OSError, ValueError, TypeError) as error:
        runtime["live_models_error"] = type(error).__name__
    try:
        result = subprocess.run(
            ["dpkg-query", "-W", "-f=${binary:Package}\t${Version}\t${db:Status-Abbrev}\n"],
            check=True, capture_output=True, text=True, timeout=20,
        )
        package_name = re.compile(r"^(?:intel-|libze|libig|libdrm|libva|linux-(?:image|headers|modules|firmware)|google-chrome)")
        runtime["installed_packages"] = {}
        for line in result.stdout.splitlines():
            name, version, status = line.split("\t")
            if status.startswith("ii") and package_name.search(name):
                runtime["installed_packages"][name] = version
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        runtime["installed_packages_error"] = type(error).__name__
    if hasattr(os, "uname"):
        runtime["kernel"] = os.uname().release
    os_release = Path("/etc/os-release")
    if os_release.is_file():
        runtime["os_release"] = os_release.read_text(encoding="utf-8").splitlines()
    runtime["local_model_assets"] = [
        path.relative_to(app).as_posix()
        for path in sorted((app / "models").rglob("*"))
        if path.is_file() and not path.is_symlink()
        and path.suffix.lower() in {".gguf", ".xml", ".onnx", ".pt", ".pth", ".safetensors", ".tflite"}
    ]
    runtime["python_models_runtime"] = {}
    for pattern in (
        "workers/*/.venv*/lib/python*/site-packages/openvino-*.dist-info",
        "workers/*/*/.venv*/lib/python*/site-packages/openvino-*.dist-info",
        "workers/*/.venv*/Lib/site-packages/openvino-*.dist-info",
    ):
        for site in sorted(app.glob(pattern)):
            runtime["python_models_runtime"][site.parent.parent.parent.parent.relative_to(app).as_posix()] = site.name
    runtime["huggingface_cache"] = {}
    hub = home / ".cache/huggingface/hub"
    for directory in sorted(hub.glob("models--*")):
        repo = directory.name.removeprefix("models--").replace("--", "/", 1)
        refs = {}
        for ref in sorted((directory / "refs").rglob("*")):
            if ref.is_file() and not ref.is_symlink() and ref.stat().st_size < 128:
                commit = ref.read_text(encoding="ascii", errors="ignore").strip()
                if re.fullmatch(r"[a-f0-9]{40,64}", commit):
                    refs[ref.relative_to(directory / "refs").as_posix()] = commit
        runtime["huggingface_cache"][repo] = refs
    runtime["running_worker_model_flags"] = []
    if os.name != "posix":
        return runtime
    for proc in Path("/proc").glob("[0-9]*"):
        try:
            if proc.stat().st_uid != os.getuid():
                continue
            cwd = (proc / "cwd").resolve(strict=True)
            if not cwd.is_relative_to(app):
                continue
            argv = (proc / "cmdline").read_bytes().decode("utf-8", errors="replace").split("\0")
        except (OSError, RuntimeError):
            continue
        flags = {}
        for index, arg in enumerate(argv[:-1]):
            option, separator, value = arg.partition("=")
            if option == "--models" and cwd.name == "wake-word-detection":
                values = []
                for item in argv[index + 1:]:
                    if item.startswith("-"):
                        break
                    if re.fullmatch(r"[\w/.:+@-]{1,350}\.(?:onnx|tflite)", item):
                        values.append(item)
                if values:
                    flags[option] = values
            if option in MODEL_FLAGS:
                value = value if separator else argv[index + 1]
                if re.fullmatch(r"[\w/.:+@-]{1,350}", value) and not value.startswith("--"):
                    flags[option] = value
        if flags:
            item = {"directory": cwd.relative_to(app).as_posix(), "flags": flags}
            if item not in runtime["running_worker_model_flags"]:
                runtime["running_worker_model_flags"].append(item)
    runtime["running_worker_model_flags"].sort(key=lambda row: (row["directory"], str(row["flags"])))
    return runtime


def walk_source(app, omitted):
    def raise_error(error):
        raise error

    for current, dirs, files in os.walk(app, followlinks=False, onerror=raise_error):
        folder = Path(current)
        omitted.extend(
            f"{(folder / name).relative_to(app).as_posix()}: symbolic link"
            for name in sorted(dirs + files)
            if (folder / name).is_symlink() and name not in SKIP_DIRS
        )
        dirs[:] = sorted(name for name in dirs if (
            name not in SKIP_DIRS
            and not name.startswith((".avatar-", ".hospital-", ".train-station-", ".bak", ".venv"))
            and not name.endswith((".bak", ".backup", "_cache", "-cache"))
            and not (folder / name).is_symlink()
            and (folder / name).relative_to(app).as_posix() not in SKIP_TREES
        ))
        for name in sorted(files):
            path = folder / name
            if not path.is_symlink() and not name.startswith(".env.") and name != ".env" and (
                not re.search(r"backup|\.before-|keyring|^credentials?\.|^token\.|^id_(?:rsa|ed25519)", name, re.I)
            ):
                yield path
            elif name == ".env.example" and not path.is_symlink():
                yield path


def add_bytes(archive, name, data, mode=0o644):
    member = tarfile.TarInfo("demo-studio-source-review/" + name)
    member.mode = mode
    member.size = len(data)
    archive.addfile(member, io.BytesIO(data))


def add_file(archive, root, path, name, *, text_only=True):
    restricted_path(root, path)
    if path.stat().st_size > MAX_BYTES:
        raise ValueError(f"larger than {MAX_BYTES // (1024 * 1024)} MiB")
    data = path.read_bytes()
    if text_only:
        data.decode("utf-8-sig")
        if b"\0" in data:
            raise ValueError("binary content")
        if path.name in {".env.example", "deployment.json"}:
            if path.name == "deployment.json":
                if data.strip():
                    data = serialize(public_value(json.loads(data)))
            else:
                lines = data.decode("utf-8-sig").splitlines()
                for index, line in enumerate(lines):
                    key, separator, _ = line.partition("=")
                    if separator and SECRET_KEY.search(key):
                        lines[index] = key + "="
                data = ("\n".join(lines) + "\n").encode("utf-8")
        if SECRET_MARKER.search(data):
            raise ValueError("possible credential")
    mode = 0o755 if path.suffix == ".sh" or path.stat().st_mode & stat.S_IXUSR else 0o644
    add_bytes(archive, name, data, mode)
    return hashlib.sha256(data).hexdigest()


def serialize(value):
    return (json.dumps(value, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def read_scenario(archive, home, data, key, label, rows):
    name = f"start_avatar_{key}.sh"
    launcher = restricted_path(home, home / name)
    script = launcher.read_text(encoding="utf-8-sig")
    kb_label = default_literal(script, "KB_NAME", "AVATAR_KB_NAME")
    kb_id_text = default_literal(script, "KB_ID", "AVATAR_KB_ID")
    if kb_label != label or not kb_id_text.isdecimal() or (int(kb_id_text), kb_label) not in rows:
        raise ValueError("launcher KB name or ID does not match current VectorDB")
    prompt = default_literal(script, "PROMPT_FILE", "AVATAR_PROMPT_FILE")
    prefix = next((p for p in ("$HOME/", "${HOME}/", "~/") if prompt.startswith(p)), None)
    prompt_path = home / prompt[len(prefix):] if prefix else Path(prompt)
    if not prompt_path.is_absolute() or not prompt_path.resolve(strict=True).is_relative_to(home / "Documents"):
        raise ValueError("default system prompt is outside Documents or cannot be resolved")
    kb_id = int(kb_id_text)
    kb_dir = data / str(kb_id)
    if kb_dir.is_symlink() or not kb_dir.is_dir():
        raise ValueError("KB document directory is missing or is a symlink")
    add_file(archive, home, launcher, f"launchers/{name}")
    prompt_digest = add_file(archive, home, prompt_path, f"scenarios/{key}/{prompt_path.name}")
    documents = []
    omitted = []
    for entry in sorted(kb_dir.iterdir()):
        if entry.name.startswith(".") or entry.name == "faissdb":
            continue
        if entry.is_dir() or entry.suffix.lower() not in KB_EXTS:
            omitted.append(f"{entry.name}: unsupported KB file or directory")
            continue
        try:
            digest = add_file(
                archive, kb_dir, entry, f"scenarios/{key}/KB_split/{entry.name}",
                text_only=entry.suffix.lower() not in {".docx", ".pdf", ".xlsx"},
            )
        except (ValueError, UnicodeError, OSError) as error:
            omitted.append(f"{entry.name}: {error}")
        else:
            documents.append({"name": entry.name, "sha256": digest})
    return {
        "kb_id_on_source": kb_id, "kb_name": label, "documents": documents,
        "omitted": omitted, "prompt": prompt_path.name, "prompt_sha256": prompt_digest,
        "skin_id_on_source": default_literal(script, "AVATAR_SKIN_ID", "AVATAR_SKIN_ID"),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, default=Path.home())
    parser.add_argument("--app", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    home = args.home.resolve(strict=True)
    app = (args.app or home / APP_PATH).resolve(strict=True)
    for name in ("setup.sh", "start.sh", "auto_start.sh", "frontend/package-lock.json"):
        restricted_path(app, app / name)
    data = (app / "workers/vectordb/data").resolve(strict=True)
    if not data.is_relative_to(app):
        raise ValueError("VectorDB data directory resolves outside the Demo Studio app")
    rows = read_kb_rows(data)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    output = (args.output or home / f"demo-studio-source-review-{stamp}.tar.gz").absolute()
    report = {"source_files": 0, "omitted_source_files": [], "scenarios": {}, "problems": []}
    descriptor = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "wb") as stream, tarfile.open(fileobj=stream, mode="w:gz") as archive:
        for path in walk_source(app, report["omitted_source_files"]):
            relative = path.relative_to(app).as_posix()
            if path.suffix.lower() not in SOURCE_EXTS and path.name not in SOURCE_NAMES:
                report["omitted_source_files"].append(relative)
                continue
            try:
                add_file(archive, app, path, f"app/{relative}")
            except (ValueError, UnicodeError) as error:
                report["omitted_source_files"].append(f"{relative}: {error}")
            else:
                report["source_files"] += 1
        upstream = app.parents[2] if app.parent.name == "ai" and app.parent.parent.name == "samples" else app
        for name in ("LICENSE", "NOTICE"):
            path = upstream / name
            if path.is_file() and not path.is_symlink():
                add_file(archive, path.parent, path, f"upstream/{name}")
        for key, label in SCENARIOS.items():
            try:
                result = read_scenario(archive, home, data, key, label, rows)
                report["scenarios"][key] = result
                print(f"{label}: {len(result['documents'])} documents", flush=True)
                if result["omitted"] or not result["documents"]:
                    report["problems"].append(f"{key}: KB files missing or skipped; see report")
            except (ValueError, UnicodeError, OSError) as error:
                report["problems"].append(f"{key}: {error}")
        report["avatar_source_videos"] = [
            {"name": path.name, "bytes": path.stat().st_size}
            for path in sorted((home / "Videos/Avatar_Videos").glob("*.mp4"))
            if path.is_file() and not path.is_symlink()
        ]
        add_bytes(archive, "review/report.json", serialize(report))
        add_bytes(archive, "review/runtime.json", serialize(public_value(capture_runtime(home, app))))
    print(f"Archive: {output}")
    print(f"Size: {output.stat().st_size / (1024 * 1024):.2f} MiB")
    for problem in report["problems"]:
        print(f"REVIEW: {problem}")
    print("Review files before sharing. The archive is an input to packaging.")
    return int(bool(report["problems"]))


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, sqlite3.Error) as error:
        raise SystemExit(f"Export failed: {error}") from error
