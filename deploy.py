"""Install a local, empty OpenViking instance. Run with Python 3.12 and uv."""
import argparse
import json
import os
import plistlib
import re
import shutil
import signal
import socket
import subprocess as sp
import sys
import time
import urllib.request as http
from pathlib import Path

REPO = Path(__file__).resolve().parent
OLLAMA = "http://127.0.0.1:11434"
EMBED = "qwen3-embedding:0.6b"
BASE = "qwen3-vl:4b-instruct"
MODEL = "openviking-qwen3-vl:4b-instruct"
CLIENT = http.build_opener(http.ProxyHandler({}))


def request(url, body=None, method=None, key=None, timeout=10):
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = "Bearer " + key
    data = None if body is None else json.dumps(body).encode()
    with CLIENT.open(http.Request(url, data, headers, method=method), timeout=timeout) as res:
        return json.load(res)


def need(condition, message):
    if not condition:
        raise SystemExit(message)


def write_new(path, content):
    with path.open("x", encoding="utf-8") as stream:
        stream.write(content)


def config(root, port):
    local = OLLAMA + "/v1"
    return {
        "server": {"host": "127.0.0.1", "port": port,
                   "cors_origins": [f"http://127.0.0.1:{port}"]},
        "storage": {"workspace": str(root / "data"), "vectordb": {"backend": "local"}},
        "embedding": {"dense": {"provider": "ollama", "model": EMBED,
                                "api_base": local, "dimension": 1024, "input": "text"},
                      "max_concurrent": 1},
        "vlm": {"provider": "openai", "api_base": local, "api_key": "ollama",
                "model": MODEL, "temperature": 0.1, "max_concurrent": 1,
                "max_tokens": 12288, "timeout": 600},
        "gateway": {"enabled": True, "default_profile": {"capture": False,
                                                          "context_types": ["memory"]}},
        "memory": {"prefetch_search_topn": 1}
    }


def layout(root, port):
    need(root != REPO and REPO not in root.parents and root != Path.home(),
         "运行目录必须独立于仓库，请指定专用目录。")
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    marker = root / ".ov-local-v1"
    if not marker.exists():
        need(not any(root.iterdir()), "拒绝使用已有内容的目录。请选择新的空目录。")
        write_new(marker, str(port))
    need(marker.read_text() == str(port), "该实例的端口不同，请核对 --port 和 --home。")
    conf = root / "ov.conf"
    expected = config(root, port)
    if not conf.exists():
        write_new(conf, json.dumps(expected, ensure_ascii=False, indent=2) + "\n")
    actual = json.loads(conf.read_text(encoding="utf-8"))
    for section in ("server", "storage"):
        need(actual[section] == expected[section], f"配置 {section} 与本地实例不符，已停止。")
    return conf


def binary(root, name):
    windows = os.name == "nt"
    return root / "venv" / ("Scripts" if windows else "bin") / (name + (".exe" if windows else ""))


def install(root):
    need(shutil.which("uv"), "请先安装 uv。")
    py = binary(root, "python")
    if not py.exists():
        sp.run(["uv", "venv", "--python", "3.12", str(root / "venv")], check=True)
    sp.run(["uv", "pip", "install", "--python", str(py), "-r", str(REPO / "requirements.txt")],
           check=True)
    sp.run([str(py), str(REPO / "studio_fix.py")], check=True)


def wait_ready(url, proc, seconds=120):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        need(proc.poll() is None, f"服务启动失败，退出码 {proc.returncode}")
        try:
            result = request(url, timeout=3)
            if result.get("status") == "ready" or "models" in result:
                return
        except (OSError, ValueError):
            pass
        time.sleep(1)
    raise SystemExit(f"服务未就绪 {url}")


def models(env):
    tags = {item["name"] for item in request(OLLAMA + "/api/tags")["models"]}
    for name in [EMBED, BASE]:
        if name not in tags:
            sp.run(["ollama", "pull", name], env=env, check=True)
    if MODEL not in tags:
        sp.run(["ollama", "create", MODEL, "-f", str(REPO / "Modelfile")], env=env, check=True)
    spec = request(OLLAMA + "/api/show", {"model": MODEL})
    need(re.search(r"(?m)^num_ctx\s+32768\s*$", spec.get("parameters", "")) and
         "thinking" not in spec.get("capabilities", []),
         "同名模型不符合 32K Instruct 配置。请核对 Ollama，未覆盖已有模型。")


def gateway(root, url):
    admin = url + "/context/admin/"
    objects = {
        "upstreams/ollama-local": dict(name="Ollama Local", protocol="chat",
            base_url=OLLAMA + "/v1", api_key="ollama", models=[MODEL],
            context_windows={MODEL: 32768}, allow_gateway_tools=False),
        "policies/local-memory": dict(name="Local memory", capture=False,
            context_types=["memory"], gateway_tools=False, recall_timeout=10)
    }
    for item, value in objects.items():
        kind, identifier = item.split("/")
        if not any(entry["id"] == identifier for entry in request(admin + kind)):
            request(admin + item, value, "PUT")
    key = root / "gateway.key"
    if not key.exists():
        need(not any(k["name"] == "Local OpenViking" for k in request(admin + "keys")),
             "该网关已有密钥但本地文件缺失，请在 Studio 核对。")
        result = request(admin + "keys", dict(name="Local OpenViking",
                         policy_id="local-memory", upstream_ids=["ollama-local"], models=[MODEL]))
        write_new(key, result["key"] + "\n")
    return key


def check(root, url):
    need(request(url + "/ready")["status"] == "ready", "OpenViking 未就绪")
    vector = request(OLLAMA + "/v1/embeddings", {"model": EMBED, "input": "本地向量测试"},
                     timeout=180)["data"][0]["embedding"]
    need(len(vector) == 1024, "向量维度错误")
    out = request(url + "/context/v1/chat/completions", {
        "model": MODEL, "messages": [{"role": "user", "content": "只输出 OK"}],
        "stream": False, "temperature": 0, "max_tokens": 64},
        key=(root / "gateway.key").read_text().strip(), timeout=240)
    message = out["choices"][0]["message"]
    need(message.get("content") and not message.get("reasoning"), "请检查模型是否为 Instruct")
    print("服务就绪，1024 维向量及网关对话测试通过。")


def serve(root, port, conf, url):
    need(shutil.which("ollama"), "请先安装 Ollama，并确认 ollama 命令可用。")
    with socket.socket() as sock:
        need(sock.connect_ex(("127.0.0.1", port)) != 0, f"端口 {port} 已被占用，不接管已有实例。")
    env = dict(os.environ, OLLAMA_HOST="127.0.0.1:11434", NO_PROXY="127.0.0.1,localhost",
               no_proxy="127.0.0.1,localhost", OPENVIKING_CONFIG_FILE=str(conf),
               LITELLM_LOCAL_MODEL_COST_MAP="True", PYTHONUNBUFFERED="1")
    children = []
    def stop(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, stop)
    try:
        try:
            request(OLLAMA + "/api/tags")
        except OSError:
            children.append(sp.Popen(["ollama", "serve"], env=env, cwd=root))
            wait_ready(OLLAMA + "/api/tags", children[-1], 45)
        models(env)
        server = sp.Popen([str(binary(root, "python")), str(REPO / "guarded_server.py"),
                           "--config", str(conf)],
                          cwd=root, env=env)
        children.append(server)
        wait_ready(url + "/ready", server, 180)
        need(server.poll() is None, "当前进程未能启动。")
        key = gateway(root, url)
        print(f"Studio {url}/studio/home\nMCP {url}/mcp\n网关密钥文件 {key}", flush=True)
        raise SystemExit(server.wait())
    except KeyboardInterrupt:
        pass
    finally:
        for proc in reversed(children):
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=30)


def autostart(root, port):
    need(sys.platform == "darwin", "登录启动选项仅支持 macOS。")
    need(shutil.which("ollama"), "请先安装 Ollama。")
    label = f"local.openviking.deploy.{port}"
    path = Path.home() / "Library/LaunchAgents" / (label + ".plist")
    path.parent.mkdir(parents=True, exist_ok=True)
    job = dict(Label=label, WorkingDirectory=str(root), RunAtLoad=True,
               ProgramArguments=[str(binary(root, "python")), str(REPO / "deploy.py"), "serve",
                                 "--home", str(root), "--port", str(port)],
               EnvironmentVariables={"PATH": str(Path(shutil.which("ollama")).parent)
                                      + ":/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"},
               StandardOutPath=str(root / "server.log"), StandardErrorPath=str(root / "server.err"))
    if not path.exists():
        with path.open("xb") as f:
            plistlib.dump(job, f)
    need(plistlib.loads(path.read_bytes()) == job, "检测到其他启动配置，未覆盖。")
    print("已配置下次登录启动", path)


def main():
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=["start", "install", "serve", "check", "autostart"])
    cli.add_argument("--port", type=int, default=1933)
    cli.add_argument("--home", type=Path, default=Path.home() / ".local/share/openviking-local")
    args = cli.parse_args()
    root = args.home.expanduser().resolve()
    need(1024 <= args.port <= 65535 and args.port != 11434, "无效端口")
    url = f"http://127.0.0.1:{args.port}"
    if args.action == "check":
        need((root / "gateway.key").is_file(), "请先运行 start 并等待网关初始化。")
        return check(root, url)
    conf = layout(root, args.port)
    if args.action in ("start", "install", "autostart"):
        if args.action == "install" or not binary(root, "openviking-server").exists():
            install(root)
    if args.action == "autostart":
        autostart(root, args.port)
    elif args.action in ("start", "serve"):
        serve(root, args.port, conf, url)


if __name__ == "__main__":
    main()
