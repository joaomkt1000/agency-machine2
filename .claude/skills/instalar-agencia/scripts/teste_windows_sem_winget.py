#!/usr/bin/env python3
"""Teste da instalação sem winget no Windows (#3241): GitHub CLI, uv e Node pelo zip oficial.
Roda em qualquer sistema (não instala nada): confere a extração, os endereços, a arquitetura e, com os zips reais já
baixados, o sha256 e as peças.
Uso: python3 .claude/skills/instalar-agencia/scripts/teste_windows_sem_winget.py [gh.zip uv.zip node.zip]   (os zips x64)"""
import hashlib
import os
import sys
import tempfile
import zipfile
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import instalar  # noqa: E402

with tempfile.TemporaryDirectory() as t:
    t = Path(t)
    # peças soltas (gh, uv): só os caminhos pedidos, gravados pelo nome
    z = t / "gh.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("LICENSE", b"-")
        f.writestr("bin/gh.exe", b"G")
        f.writestr("outra/bin/gh.exe", b"X")   # outro caminho: não entra
    d = t / "d1"
    assert instalar._extrair_zip(z, d, pecas=("bin/gh.exe",)) == ["gh.exe"]
    assert sorted(p.name for p in d.iterdir()) == ["gh.exe"] and (d / "gh.exe").read_bytes() == b"G"

    # pasta inteira (Node): só o que está dentro da raiz, sem ela no caminho
    z = t / "node.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("node-v1-win-x64/node.exe", b"N")
        f.writestr("node-v1-win-x64/npm.cmd", b"M")
        f.writestr("node-v1-win-x64/node_modules/npm/package.json", b"{}")
        f.writestr("node-v1-win-x64/", b"")
        f.writestr("fora-da-raiz.txt", b"X")
    d = t / "d2"
    assert instalar._extrair_zip(z, d, raiz="node-v1-win-x64") == ["node.exe", "node_modules/npm/package.json", "npm.cmd"]
    assert not (d / "fora-da-raiz.txt").exists() and (d / "node_modules" / "npm" / "package.json").is_file()

    # caminho que tenta sair da pasta: recusa o zip inteiro
    z = t / "mau.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("node-v1-win-x64/node.exe", b"N")
        f.writestr("node-v1-win-x64/../../fora.exe", b"X")
    try:
        instalar._extrair_zip(z, t / "d3", raiz="node-v1-win-x64")
        raise AssertionError("aceitou um caminho fora da pasta")
    except ValueError:
        pass
    assert not (t / "fora.exe").exists()

# arquitetura: o Windows diz a verdade nas variáveis, mesmo com o Python emulado
salvo = {k: os.environ.get(k) for k in ("PROCESSOR_ARCHITEW6432", "PROCESSOR_ARCHITECTURE")}
try:
    os.environ.pop("PROCESSOR_ARCHITEW6432", None)
    os.environ["PROCESSOR_ARCHITECTURE"] = "ARM64"
    assert instalar._arq_windows() == "arm64"
    os.environ["PROCESSOR_ARCHITECTURE"] = "AMD64"
    os.environ["PROCESSOR_ARCHITEW6432"] = "ARM64"
    assert instalar._arq_windows() == "arm64"
    os.environ.pop("PROCESSOR_ARCHITEW6432")
    if instalar.platform.machine().upper() != "ARM64":
        assert instalar._arq_windows() == "x64"
finally:
    for k, v in salvo.items():
        os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)

# endereços e sha256 fixos
esperado = {
    "gh": ("https://github.com/cli/cli/releases/download/v2.104.0/gh_2.104.0_windows_amd64.zip",
           "https://github.com/cli/cli/releases/download/v2.104.0/gh_2.104.0_windows_arm64.zip"),
    "uv": ("https://github.com/astral-sh/uv/releases/download/0.11.16/uv-x86_64-pc-windows-msvc.zip",
           "https://github.com/astral-sh/uv/releases/download/0.11.16/uv-aarch64-pc-windows-msvc.zip"),
    "node": ("https://nodejs.org/dist/v24.22.1/node-v24.22.1-win-x64.zip",
             "https://nodejs.org/dist/v24.22.1/node-v24.22.1-win-arm64.zip"),
}
for nome, (x64, arm64) in esperado.items():
    c = instalar.FIXOS_WINDOWS[nome]
    assert c["url"].format(v=c["v"], a=c["a"]["x64"]) == x64, nome
    assert c["url"].format(v=c["v"], a=c["a"]["arm64"]) == arm64, nome
    assert all(len(s) == 64 for s in c["sha"].values()), nome
    assert c["v"] == instalar.FIXOS[nome]["v"], f"{nome}: versão diferente da do macOS"
assert instalar.WINDOWS_SEM_WINGET == ("gh", "node", "uv", "ffmpeg")
assert set(instalar.WINDOWS_SEM_WINGET) <= {f[0] for f in instalar.FERRAMENTAS}

# zips reais (x64): sha256 e peças
if len(sys.argv) > 1:
    for real, nome in zip(sys.argv[1:4], ("gh", "uv", "node")):
        c = instalar.FIXOS_WINDOWS[nome]
        h = hashlib.sha256()
        with open(real, "rb") as f:
            for b in iter(lambda: f.read(1 << 20), b""):
                h.update(b)
        assert h.hexdigest() == c["sha"]["x64"], (nome, h.hexdigest())
        with tempfile.TemporaryDirectory() as t:
            if c["pecas"]:
                feitos = instalar._extrair_zip(real, t, pecas=c["pecas"])
                assert feitos == sorted(p.rsplit("/", 1)[-1] for p in c["pecas"]), (nome, feitos)
            else:
                feitos = instalar._extrair_zip(real, t, raiz=f"node-v{c['v']}-win-x64")
                assert "node.exe" in feitos and "npm.cmd" in feitos and "npx.cmd" in feitos, nome
            print(f"zip real {nome}: sha256 confere; {len(feitos)} arquivo(s)")
print("ok")
