#!/usr/bin/env python3
"""instalar.py · motor da instalação do Agency Machine (skill instalar-agencia).

  python3 instalar.py ferramentas             confere Claude Code, Git, GitHub CLI, Python, Node e ffmpeg (e o uv, do editor de vídeo)
  python3 instalar.py instalar <nome>...      instala sem senha o que falta: no macOS (Homebrew se já existe; senão, na pasta do usuário);
                                              no Windows, gh, node, uv e ffmpeg na pasta do usuário, sem winget e sem administrador
  python3 instalar.py direito                 confere o login do GitHub e o acesso ao repositório; grava o registro de instalação
  python3 instalar.py produto                 só com o acesso confirmado: baixa o produto do repositório, confere e põe na pasta
  python3 instalar.py preparar --dono "Nome"  pasta da mídia e arquivos desta máquina
  python3 instalar.py banco                   baixa o banco de mídia essencial do repositório (só com o acesso confirmado) e põe na pasta da mídia
  python3 instalar.py banco-trocar            no banco já instalado, põe as peças novas e tira as que saíram do produto (mostra; com --aplicar, faz; com --completo, traz também as peças do pacote completo que este computador ainda não tem)
  python3 instalar.py conferir                conferência final: cada item em "ok" ou "falta"
  python3 instalar.py preferencias            configurações recomendadas (Automático, Opus mais recente, esforço médio): mostra; ligar, voltar e recusar, só com a resposta da pessoa
  python3 instalar.py antigo                  diz se há um Agency Machine das versões 6 a 9 neste computador (só lê; anota onde ele está)

Rode da raiz do cofre (ou passe --cofre). No Windows, `py -3` ou `python` no lugar de `python3`.
Só biblioteca padrão. Pode rodar de novo: o que já está feito é pulado.
Nunca apaga nada, com uma exceção: o banco-trocar tira peça antiga do banco de mídia, e ficha de página das versões 6 e 7, que é igual, no nome e no sha256, à da lista do produto.
Depois de instalado o produto, nunca altera arquivo dele (os da lista _Sistema/manifesto.json).
"""
import argparse
import datetime
import gzip
import hashlib
import http.client
import json
import os
import platform
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.dont_write_bytecode = True          # nada de __pycache__ dentro do cofre da pessoa

REPO = os.environ.get("AGENCY_MACHINE_REPO") or "agency-machine/cofre"
WINDOWS = os.name == "nt"
MAC = sys.platform == "darwin"
# Antivírus que confere as conexões seguras (Avast, Kaspersky, ESET…) põe o certificado dele só na lista do Windows.
# A mesma regra está em instalar.py, atualizar.py, base.py (suporte), orquestrador.py e content_machine.py: mudou uma, mude as cinco.
# O Git do Windows usa a lista própria (OpenSSL) e falha com estas mensagens; o navegador e o gh passam.
ERRO_CERTIFICADO = re.compile(r"SSL certificate problem|unable to get local issuer certificate|certificate verify failed|"
                              r"self[- ]signed certificate|OpenSSL verify result", re.I)
ERRO_REVOGACAO = re.compile(r"CRYPT_E_NO_REVOCATION_CHECK|CRYPT_E_REVOCATION_OFFLINE|revocation", re.I)
ONDE_ADQUIRIR = "agencymachine.com.br"
ONDE_FORMULARIO = "pelo formulário que fica na área de membros, embaixo da aula que ensina a criar a conta do GitHub"
ONDE_SUPORTE = "agencymachine.com.br/suporte"
# Registro da instalação do nosso lado (conta do GitHub + código embaralhado do computador). A variável é só para teste.
REGISTRO_URL = os.environ.get("AGENCY_MACHINE_REGISTRO") or "https://spnciftcgogqufojcrxi.supabase.co/functions/v1/install-register"

PADRAO_MIDIA = "05-Midia"
BANCO_PREMIUM = PADRAO_MIDIA + "/Banco-Premium"   # nome lógico; mora em Bancos/Banco-Premium, na pasta da mídia (igual ao comum.py do editor)
# Banco de mídia "essencial com acabamento": anexo de uma versão marcada no repositório do produto (só baixa quem tem acesso).
# São dois pacotes: o inicial, que a instalação nova baixa (uma amostra de cada família; o resto vem peça a peça, quando o projeto pede),
# e o essencial, completo, que o banco-trocar baixa para quem ainda tem o banco anterior ou pede mais variedade (--completo). Parte dos ícones 3D e das trilhas não está nele: o Edit Machine baixa uma a uma.
# O sha256 é a identidade do arquivo.
BANCO_ESSENCIAL = {"marca": "banco-essencial-4", "arquivo": "Banco-Essencial-4.zip", "bytes": 999237348,
                   "sha256": "e75ff52b6edb03c28bfb6d9dfe84643bb64c35c9dfdce52476b814f711c5067b", "bancos": ("Banco-Estudio",)}
BANCO_INICIAL = {"marca": "banco-essencial-4", "arquivo": "Banco-Inicial-4.zip", "bytes": 559933385,
                 "sha256": "6abeaf736b017e2b7099c09fdae7040e13f6d96b228ef615d0615b386b530869"}
# Na troca, quem precisa de poucas peças não baixa o pacote: baixa cada uma do repositório (a mesma lista do Edit Machine) e este zip pequeno,
# com os catálogos, os recibos, os créditos e o manifesto do essencial.
BANCO_PAPEIS = {"marca": "banco-essencial-4", "arquivo": "Banco-Papeis-4.zip", "bytes": 728835,
                "sha256": "f9ccfc09f5fa5cd5aa7e0a7b5105ca21bc5bf7a218d564e99f4c6a4d3873ef90"}
PECAS_AVULSAS = ".claude/skills/edit-machine-linha-do-tempo/scripts/pecas_github.json"
LIXO_DO_SISTEMA = (".DS_Store", "Thumbs.db", "desktop.ini")   # numa pasta de banco, não contam como conteúdo da pessoa
MIDIA_NO_COFRE = ("CLAUDE.md", ".gitkeep", ".DS_Store")   # o que pode existir em 05-Midia dentro do cofre
# A pasta da mídia espelha o cofre: 00-Entrada (o dono joga), 02-Projetos/<Negocio>/<projeto>/4-Entregas/<tipo>/<peça>/
# com bruto/, trabalho/ e final/, Bancos (o que se reutiliza) e _Arquivo. Em _Sistema fica o que as skills de página,
# espião e arrumação guardam fora do cofre (codigo, coletas, pacotes, caches): é a pasta da linha gemea_dir.
SUBPASTAS = ("00-Entrada", "02-Projetos", "Bancos", "_Arquivo")
PASTA_SISTEMA = "_Sistema"
SUBPASTAS_SISTEMA = ("codigo", "coletas", "pacotes", "caches")
LEIA_ME_MIDIA = """# Pasta de mídia

Espelho do cofre para arquivos pesados. As regras estão em `05-Midia/CLAUDE.md`, dentro do cofre.

- `00-Entrada/`: jogue aqui o que chegou (gravação, foto, export). O agente arruma.
- `02-Projetos/`: a mídia de cada peça, no mesmo caminho do arquivo dela no cofre (`bruto/`, `trabalho/`, `final/`).
- `Bancos/`: o que se reutiliza.
- `_Arquivo/`: o que saiu de cena.
- `_Sistema/`: o que as skills guardam fora do cofre (código de página, coletas, pacotes e caches). Não precisa mexer.
"""
NUVEM = ("CloudStorage", "Google Drive", "GoogleDrive", "Meu Drive", "My Drive", "Mi unidad", "iCloud", "Mobile Documents", "OneDrive", "Dropbox")
INI, FIM = "<!-- agency-machine:maquina:inicio -->", "<!-- agency-machine:maquina:fim -->"

# Versões fixas do macOS sem Homebrew, conferidas pelo sha256. Trocar versão e sha256 juntos.
# Node, GitHub CLI e uv vêm do site de quem os faz; ffmpeg e ffprobe vêm do projeto ffmpeg-static
# (compilação de terceiro, no GitHub), porque o ffmpeg não publica binário próprio para macOS.
FIXOS = {
    "node": {"v": "24.22.1", "sha": {"arm64": "89c682593d76cd44233fa53b1563264e7de9cbb189cad169135c5b4fadfbc0a7",
                                     "x64": "d132557e7ee2b85af08b0c8c34338e65c6430f2238d01f727728ef42dc83b035"}},
    "gh": {"v": "2.104.0", "sha": {"arm64": "23b12706219b9892e44236f988444a24adcf29284e16b35e03ba5b863fb6eb8e",
                                   "x64": "a8c2a708dbae89dc7c05ba7b0beafc95bd8d09ab4a3505467b77d32ebf364dc6"}},
    "uv": {"v": "0.11.16", "sha": {"arm64": "2b25be1af546be330b340b0a76b99f989daa6d92678fdffb87438e661e9d88fb",
                                   "x64": "6b91ae3de155f51bd1f5b74814821c79f016a176561f252cd9ddfb976939af2e"}},
    "ffmpeg": {"v": "b6.1.1", "sha": {"arm64": "8923876afa8db5585022d7860ec7e589af192f441c56793971276d450ed3bbfa",
                                      "x64": "929b375c1182d956c51f7ac25e0b2b0411fb01f6f407aa15c9758efeb4242106"}},
    "ffprobe": {"v": "b6.1.1", "sha": {"arm64": "d986a8ec7b030899fe66a8a288ed809a3543338705a3ce178cfb85869c5d80be",
                                       "x64": "d4da574d6e2e197bd259b47d69cf262df9e312af24ad960444f6d806d3d4c186"}},
}

# ffmpeg do Windows sem o winget (quando o winget fica parado sem baixar, #2303): a mesma compilação que o winget instala
# (Gyan.FFmpeg, "full build"), baixada direto do GitHub de quem a publica e conferida pelo sha256. Trocar versão e sha256 juntos.
FFMPEG_WINDOWS = {"v": "9.1", "sha": "f9a83be8f97b8989a223a15e4af234accd0842bacf7c126af5a3aae759785e48",
                  "url": "https://github.com/GyanD/codexffmpeg/releases/download/{v}/ffmpeg-{v}-full_build.zip"}

# GitHub CLI, Node e uv do Windows sem o winget (winget quebrado, 0x8a15000f, ou conta sem administrador, #3241): o zip
# oficial de quem os faz, nas mesmas versões do macOS, conferido pelo sha256 (o da lista que cada um publica). Trocar
# versão e sha256 juntos. `pecas`: o que sai do zip para a pasta do usuário (.local\bin); o Node vai inteiro para a pasta
# dele (o npm e o npx precisam do node_modules ao lado).
FIXOS_WINDOWS = {
    "gh": {"v": "2.104.0", "url": "https://github.com/cli/cli/releases/download/v{v}/gh_{v}_windows_{a}.zip",
           "a": {"x64": "amd64", "arm64": "arm64"}, "pecas": ("bin/gh.exe",),
           "sha": {"x64": "08c06d10482f12c478018cd259f64acbd5f625712cadf331aad19ba973c879e5",
                   "arm64": "d56fbf5b9ad32e5985e3e7e1d8f4d28ae2994618986cd2cba9b50ac710dffe01"}},
    "uv": {"v": "0.11.16", "url": "https://github.com/astral-sh/uv/releases/download/{v}/uv-{a}-pc-windows-msvc.zip",
           "a": {"x64": "x86_64", "arm64": "aarch64"}, "pecas": ("uv.exe", "uvx.exe", "uvw.exe"),
           "sha": {"x64": "dd9d6d6554bfab265bfa98aa8e8a406c5c3a7b97582f93de1f4d48d9154a0395",
                   "arm64": "e4f8e70eb21f0f4efd2eeb159ab289f9a16057d59881a4475758be4ce39bc8c5"}},
    "node": {"v": "24.22.1", "url": "https://nodejs.org/dist/v{v}/node-v{v}-win-{a}.zip",
             "a": {"x64": "x64", "arm64": "arm64"}, "pecas": None,
             "sha": {"x64": "d2046d28c2c3dcd211ac5145c0bf30e2047ef9dfb306693c8c6e2eccd8b95fa5",
                     "arm64": "a0c807319fede24c4a0d8f84564c82a619bd313b16b10c007c383c2609e99171"}},
}
WINDOWS_SEM_WINGET = ("gh", "node", "uv", "ffmpeg")   # o que o `instalar` instala no Windows, nesta ordem

# nome · rótulo · para quê · obrigatória · fórmula do Homebrew · id do winget
FERRAMENTAS = (
    ("claude", "Claude Code", "o assistente que trabalha no cofre", True, None, None),
    ("git", "Git", "baixa as atualizações (e, no Windows, dá ao Claude o terminal Bash)", True, "git", "Git.Git"),
    ("gh", "GitHub CLI", "o login do GitHub pelo navegador", True, "gh", "GitHub.cli"),
    ("python", "Python", "roda os scripts das skills", True, "python", "Python.Python.3.12"),
    ("node", "Node.js", "páginas e vídeos animados", True, "node", "OpenJS.NodeJS.LTS"),
    ("ffmpeg", "ffmpeg", "tira áudio e monta vídeo", True, "ffmpeg", "Gyan.FFmpeg"),
    ("uv", "uv", "monta o ambiente do editor de vídeo", False, "uv", "astral-sh.uv"),
)


# ───────────────────────── apoio ─────────────────────────

def casa_base():
    return Path(os.environ.get("AGENCY_MACHINE_HOME") or Path.home() / ".agency-machine")


def posix(p):
    return str(p).replace("\\", "/")


def agora():
    return datetime.datetime.now().astimezone().replace(microsecond=0).isoformat()


def ler_json(p, padrao=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8-sig"))   # o Bloco de Notas pode gravar com BOM
    except (OSError, ValueError):
        return padrao


def gravar_json(p, d):
    p = Path(p)
    if p.is_symlink():   # configuração guardada noutro lugar (dotfiles): grava no destino, sem trocar o link por arquivo
        p = p.resolve()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".novo-am")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if p.exists():
        try:
            shutil.copymode(p, tmp)   # mantém a permissão do original (ex.: 600 no settings.json do Claude)
        except OSError:
            pass
    os.replace(tmp, p)


MANIFESTO = "_Sistema/manifesto.json"
# O que vem do repositório na primeira instalação e depois é do dono (a atualização nunca toca).
SEMENTES = ("_Sistema/config.md", "_Sistema/Erros-Corrigidos.md", ".obsidian/", "01-Base/Cardapio/",
            "00-Entrada/", "02-Projetos/", "03-Validados/", "04-Mercado/", "05-Midia/", "06-Dados/")


def achar_cofre(arg):
    """A pasta do Agency Machine: a do zip de partida (só o instalador) ou a já instalada."""
    cofre = Path(arg or ".").expanduser().resolve()
    if not (cofre / "CLAUDE.md").is_file() or not (cofre / ".claude" / "skills" / "instalar-agencia" / "SKILL.md").is_file():
        sys.exit(f"PAREI: {cofre} não é a pasta do Agency Machine (não achei o CLAUDE.md e a skill de instalação). "
                 "Rode o comando da raiz da pasta descompactada (a que tem o CLAUDE.md), ou passe --cofre \"<pasta>\".")
    dentro_de = next((p for p in cofre.parents if cofre_antigo(p)), None)
    if dentro_de:
        sys.exit(f"PAREI: {cofre} está dentro de um Agency Machine de uma versão anterior ({dentro_de}). A versão nova fica em outra pasta, fora dele: "
                 "mova esta pasta inteira para fora (por exemplo, para Documentos) e rode de lá. Nada foi alterado na pasta antiga.")
    if cofre_antigo(cofre):
        sys.exit(f"PAREI: {cofre} é um Agency Machine de uma versão anterior. A versão nova não se instala por cima dele: "
                 "descompacte o zip numa pasta nova e vazia e rode de lá. Se o zip já foi descompactado aqui dentro, não faça mais nada nesta pasta e peça ajuda ao suporte (support.agencymachine.com.br/suporte).")
    return cofre


def instalado(cofre):
    """O produto já desceu para esta pasta? (o zip de partida não traz a lista de produto)"""
    return isinstance((ler_json(cofre / "_Sistema" / "manifesto.json") or {}).get("arquivos"), dict)


def versao_do(cofre):
    """A versão do produto instalado, lida da lista de produto. O VERSION do zip de partida não é versão de produto."""
    v = (ler_json(cofre / "_Sistema" / "manifesto.json") or {}).get("versao")
    return v.strip().lstrip("v") if isinstance(v, str) else ""


# ───────────────────────── Agency Machine das versões 6 a 9 no mesmo computador ─────────────────────────

def cofre_antigo(pasta):
    """A pasta é um Agency Machine das versões 6 a 9? Tem a marca do instalador antigo e não tem a lista de produto da 10."""
    try:
        pasta = Path(pasta)
        if not pasta.is_dir() or instalado(pasta):
            return False
        if (pasta / ".cofre-semente").is_file():
            return True
        if (pasta / ".claude" / "skills" / "instalar-agencia").exists():
            return False                       # tem o instalador novo e não tem a marca do antigo: é um cofre novo em instalação ou em conserto
        d = ler_json(pasta / "_Sistema" / "versao.json")
        return isinstance(d, dict) and bool((d.get("pacotes") or {}).get("front")) and (pasta / "02-Projetos").is_dir()
    except OSError:
        return False


def versao_antiga(pasta):
    """A versão que o instalador antigo anotou (.cofre-semente ou _Sistema/versao.json), ou '' se não deu para ler."""
    try:
        for linha in (Path(pasta) / ".cofre-semente").read_text(encoding="utf-8", errors="replace").splitlines():
            if linha.startswith("versao="):
                return linha[7:].strip()
    except OSError:
        pass
    d = ler_json(Path(pasta) / "_Sistema" / "versao.json")
    return str(((d or {}).get("pacotes") or {}).get("front") or "") if isinstance(d, dict) else ""


def arquivo_dos_antigos():
    return casa_base() / "cofre-antigo.json"


def antigos_no_computador():
    """Pastas de Agency Machine antigo neste computador: a do registro principal, as já anotadas e as de ~/Cofres (o lugar padrão do instalador antigo)."""
    candidatos = []
    reg = Path.home() / ".cofre-semente.env"
    if reg.is_file():
        c = cofre_do_registro(reg)
        if c:
            candidatos.append(c)
    for item in ((ler_json(arquivo_dos_antigos()) or {}).get("cofres") or []):
        if isinstance(item, dict) and item.get("pasta"):
            candidatos.append(Path(item["pasta"]))
    try:
        candidatos += sorted(x for x in (Path.home() / "Cofres").iterdir() if x.is_dir())
    except OSError:
        pass
    vistos, achados = set(), []
    for c in candidatos:
        try:
            chave = str(Path(c).expanduser().resolve())
        except OSError:
            continue
        if chave not in vistos and cofre_antigo(chave):
            vistos.add(chave)
            achados.append(Path(chave))
    return achados


def anotar_antigos(achados):
    """Guarda onde estão as pastas antigas: é o que a skill trazer-da-versao-antiga lê. Nada é escrito na pasta antiga."""
    if not achados:
        return
    gravar_json(arquivo_dos_antigos(), {"cofres": [{"pasta": str(c), "versao": versao_antiga(c), "visto_em": agora()} for c in achados]})


def cmd_antigo(a):
    achados = antigos_no_computador()
    anotar_antigos(achados)
    if not achados:
        print("ANTIGO: nenhum")
        return 0
    for c in achados:
        print(f"ANTIGO: {posix(c)} · versão {versao_antiga(c) or 'não anotada'}")
    print("Essa pasta não é tocada pela instalação. A versão nova vai para OUTRA pasta. Depois de instalar, a skill trazer-da-versao-antiga copia de lá o que é da pessoa.")
    return 0



def path_de_terminal_novo():
    """O PATH que um terminal aberto agora teria. No Windows vem do registro (usuário + sistema)."""
    if os.environ.get("AGENCY_MACHINE_PATH"):   # só para teste: finge uma máquina sem as ferramentas
        return os.environ["AGENCY_MACHINE_PATH"]
    if not WINDOWS:
        return _path_do_shell()
    import winreg
    partes = []
    for raiz, chave in ((winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
                        (winreg.HKEY_CURRENT_USER, "Environment")):
        try:
            with winreg.OpenKey(raiz, chave) as k:
                partes.append(os.path.expandvars(winreg.QueryValueEx(k, "Path")[0]))
        except OSError:
            pass
    return ";".join(partes)


_PATH_SHELL = None
# Onde o instalador oficial do Claude Code põe o programa no Windows (code.claude.com/docs/en/setup, desinstalação)
CLAUDE_WINDOWS = Path.home() / ".local" / "bin" / "claude.exe"


def _path_do_shell():
    """macOS e Linux: pergunta ao shell de login qual PATH um terminal novo recebe (lê o .zprofile e o .zshrc).
    O shell roda com o ambiente limpo, sem o PATH deste terminal: senão ele herdaria o que só vale aqui.
    Se o shell não responder, vale o PATH deste terminal."""
    global _PATH_SHELL
    if _PATH_SHELL is None:
        shell = os.environ.get("SHELL") or "/bin/zsh"
        try:
            limpo = {"HOME": str(Path.home()), "SHELL": shell, "TERM": "dumb",
                     "USER": os.environ.get("USER", ""), "LOGNAME": os.environ.get("LOGNAME", os.environ.get("USER", "")),
                     "LANG": os.environ.get("LANG", "en_US.UTF-8")}
            r = subprocess.run([shell, "-ilc", 'printf "__AM__%s__AM__" "$PATH"'], capture_output=True, text=True,
                               timeout=20, stdin=subprocess.DEVNULL, encoding="utf-8", errors="replace", env=limpo)
            m = re.search(r"__AM__(.*?)__AM__", r.stdout or "", re.S)
            _PATH_SHELL = m.group(1) if m and m.group(1) else os.environ.get("PATH", "")
        except (OSError, subprocess.TimeoutExpired):
            _PATH_SHELL = os.environ.get("PATH", "")
    return _PATH_SHELL


I = ".claude/skills/instalar-agencia/scripts/instalar.py"


PYTHON3_DESTE_TERMINAL = shutil.which("python3") or ""   # antes de este processo ganhar as pastas de um terminal novo


def motor():
    """Como chamar este script de novo, do jeito que funciona no terminal em que o Claude está. No Windows é o
    endereço completo do Python que está rodando agora: o nome `python3` (e às vezes o `py`) só passa a valer
    num terminal aberto depois. O `&` na frente é do PowerShell; no Bash, a mesma linha sem ele."""
    if WINDOWS:
        return f'& "{posix(sys.executable)}" {I}'
    return f"python3 {I}"


def enxergar_o_que_acabou_de_entrar():
    """Junta ao PATH deste processo as pastas que um terminal novo teria. Quem roda este script é o Claude, e ele
    guarda o PATH de quando foi aberto: sem isto, a ferramenta instalada agora só apareceria depois de fechar e
    abrir o terminal. No Windows, as pastas do terminal novo vão na frente, na ordem dele (é o que faz o python3
    criado pela instalação ganhar do atalho da Microsoft Store); no Mac, só entram no fim. Nada é tirado."""
    if os.environ.get("AGENCY_MACHINE_PATH"):
        return
    try:
        novo = [x for x in path_de_terminal_novo().split(os.pathsep) if x]
    except Exception:
        return
    norma = (lambda x: x.rstrip("\\/").lower()) if WINDOWS else (lambda x: x.rstrip("/"))
    atuais = [x for x in os.environ.get("PATH", "").split(os.pathsep) if x]
    ordem = (novo + atuais) if WINDOWS else (atuais + novo)
    visto, juntas = set(), []
    for pasta in ordem:
        if norma(pasta) not in visto:
            visto.add(norma(pasta))
            juntas.append(pasta)
    os.environ["PATH"] = os.pathsep.join(juntas)


def _bash_do_git():
    """Windows: o bash que vem com o Git (o `bash` solto pode ser o do WSL, em System32, ou não existir)."""
    git = shutil.which("git")
    if git:
        for raiz in (Path(git).resolve().parent.parent, Path(git).resolve().parent.parent.parent):
            for rel in ("bin/bash.exe", "usr/bin/bash.exe"):
                if (raiz / rel).is_file():
                    return str(raiz / rel)
    for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"), os.environ.get("LOCALAPPDATA", "") + "\\Programs"):
        if base and (Path(base) / "Git" / "bin" / "bash.exe").is_file():
            return str(Path(base) / "Git" / "bin" / "bash.exe")
    return None


def cmd_rodar(a):
    """Roda um comando com o PATH de um terminal novo (o `main` já juntou). É por aqui que o Claude chama o `gh`
    e o preparo do editor logo depois de instalar as ferramentas, sem fechar o terminal."""
    cmd = [x for x in a.comando]
    if cmd[:1] == ["--"]:
        cmd = cmd[1:]
    if not cmd:
        print("  falta  diga o comando: instalar.py rodar -- <comando>")
        return 2
    exe = _bash_do_git() if WINDOWS and cmd[0].lower() in ("bash", "bash.exe") else None
    exe = exe or shutil.which(cmd[0])
    if not exe:
        print(f"  falta  não achei o programa `{cmd[0]}` nem no PATH de um terminal novo. Rode `ferramentas` para ver o que falta.")
        return 127
    sys.stdout.flush()
    try:
        return subprocess.call([exe] + cmd[1:])
    except OSError as e:
        print(f"  falta  não consegui rodar `{cmd[0]}`: {e}")
        return 126


def rodar(cmd, tempo=30):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=tempo, encoding="utf-8", errors="replace")
        return r.returncode, (r.stdout or "").strip(), (r.stderr or "").strip()
    except (OSError, subprocess.TimeoutExpired) as e:
        return 127, "", str(e)


def tem_brew():
    return MAC and not os.environ.get("AGENCY_MACHINE_SEM_BREW") and bool(shutil.which("brew", path=path_de_terminal_novo()))


def mac_intel():
    """Mac com processador Intel (não o Python Intel rodando pelo Rosetta num Mac Apple)."""
    if not MAC or platform.machine() != "x86_64":
        return False
    return rodar(["sysctl", "-n", "hw.optional.arm64"], 5)[1] != "1"


def usar_brew():
    """O Homebrew instala as ferramentas só no Mac Apple. No Mac Intel ele deixou de ter pacote pronto e tenta compilar
    (o ffmpeg quebra no meio, medido no macOS 26): lá vale sempre o arquivo oficial na pasta do usuário, conferido pelo sha256."""
    return tem_brew() and not mac_intel()


def tentativas_git_windows(codigo, erro):
    """Depois de um Git que falhou por certificado no Windows, as configurações a tentar, em ordem: a lista de certificados
    do Windows (a que o navegador usa) e, só se o erro for da conferência de revogação, a mesma lista sem essa conferência.
    Fora do Windows, ou com outro erro, nada a tentar."""
    if not WINDOWS or codigo == 0:
        return []
    sem_revogacao = ["-c", "http.sslBackend=schannel", "-c", "http.schannelCheckRevoke=false"]
    if ERRO_CERTIFICADO.search(erro or ""):
        return [["-c", "http.sslBackend=schannel"], sem_revogacao]
    if ERRO_REVOGACAO.search(erro or ""):   # o Git já usa a lista do Windows e o antivírus barra só a conferência de revogação
        return [sem_revogacao]
    return []


def contextos_ssl_extra():
    """Contextos a tentar quando o certificado do site não confere (SSLCertVerificationError), depois do padrão:
    os certificados do sistema (o Python do python.org no Mac vem sem eles) e a conferência sem a regra estrita do
    Python 3.13+ (VERIFY_X509_STRICT), que recusa o certificado que um antivírus põe no meio da conexão.
    A cadeia de certificados e o nome do site continuam conferidos em todos."""
    import ssl
    cas = [ca for ca in ("/etc/ssl/cert.pem", "/etc/ssl/certs/ca-certificates.crt") if os.path.isfile(ca)]
    ctxs = [ssl.create_default_context(cafile=ca) for ca in cas]
    estrito = getattr(ssl, "VERIFY_X509_STRICT", 0)
    if estrito:
        for ca in [None, *cas]:
            ctx = ssl.create_default_context(cafile=ca)
            ctx.verify_flags &= ~estrito
            ctxs.append(ctx)
    return ctxs


# ───────────────────────── ferramentas ─────────────────────────

def _versao(exe, nome):
    cod, out, err = rodar([exe, "-version" if nome in ("ffmpeg", "ffprobe") else "--version"], 20)
    linha = (out or err).splitlines()[0].strip() if (out or err) else ""
    return cod, linha


NODE_MINIMO = (22, 19)   # o que o pacote hyperframes declara em "engines"


def _numero(linha):
    m = re.search(r"(\d+)\.(\d+)", linha)
    return (int(m.group(1)), int(m.group(2))) if m else (0, 0)


def situacao(nome):
    """(estado, detalhe): 'ok' · 'falta' · 'path' (funciona aqui, mas um terminal novo não acha) ·
    'reabrir' (instalada, mas este terminal ainda não acha: precisa fechar e abrir) ·
    'antigo' (só o Node: funciona, mas é mais velho que o editor de vídeo pede)."""
    novo = path_de_terminal_novo()
    candidatos = {"python": ("python", "python3", "py") if WINDOWS else ("python3", "python")}.get(nome, (nome,))
    for cand in candidatos:
        exe = shutil.which(cand, path=novo)
        aqui = shutil.which(cand)
        fora_do_path = WINDOWS and nome == "claude" and not exe and not aqui and CLAUDE_WINDOWS.is_file()
        if fora_do_path:
            aqui = str(CLAUDE_WINDOWS)   # instalado pelo instalador oficial, mas a pasta não está no PATH
        so_aqui = not exe and bool(aqui)
        so_novo = bool(exe) and not aqui and not os.environ.get("AGENCY_MACHINE_PATH")
        if WINDOWS and nome == "claude":
            so_novo = False   # quem roda este script é o próprio Claude: não há por que mandar reabrir o terminal por ele
        exe = exe or aqui
        if not exe:
            continue
        if WINDOWS and "\\windowsapps\\" in exe.lower() and nome == "python":
            continue   # atalho da Microsoft Store: só abre a loja
        if MAC and nome in ("git", "python") and exe.startswith("/usr/bin/"):
            if rodar(["xcode-select", "-p"], 10)[0] != 0:   # /usr/bin/git e /usr/bin/python3 são atalhos que abrem a janela da Apple
                continue
        cod, linha = _versao(exe, nome)
        if cod != 0 or not linha:
            continue
        if nome == "python" and (not linha.startswith("Python 3") or _numero(linha) < (3, 9)):
            continue
        if nome == "node" and _numero(linha) < (18, 0):
            return "falta", f"{linha} é antigo: precisa do Node 18 ou mais novo"
        if nome == "node" and _numero(linha) < NODE_MINIMO:
            # o HyperFrames (efeitos e legendas do editor de vídeo) pede o Node 22.19+; com o 18 ou o 20, o `ferramentas`
            # dizia ok e o passo 6 parava (instalação real num Ubuntu, 10/12/2026). O resto do produto funciona: é aviso, não falta.
            return "antigo", f"{linha} · {exe} · o editor de vídeo precisa do Node {NODE_MINIMO[0]}.{NODE_MINIMO[1]} ou mais novo"
        if nome == "ffmpeg":
            if not (shutil.which("ffprobe", path=novo) or shutil.which("ffprobe")):
                return "falta", "achei o ffmpeg, mas não o ffprobe"
            linha = " ".join(linha.split()[:3])
        if so_aqui and fora_do_path:
            return "path", f"{linha} · instalado em {exe}, mas a pasta não está no PATH: digitar claude num terminal novo não abre"
        if so_aqui:
            return "path", f"{linha} · funciona neste terminal, mas falta no PATH do usuário ({exe})"
        if so_novo:
            return "reabrir", f"{linha} · instalado em {exe}, mas este terminal ainda não enxerga"
        return "ok", f"{linha} · {exe}"
    return "falta", ""


def python3_no_windows():
    """Windows: as skills chamam `python3`, e o Python do Windows só traz `python`. ('ok'|'falta'|'reabrir', detalhe)."""
    novo = path_de_terminal_novo()
    exe = shutil.which("python3", path=novo)
    if not exe or "\\windowsapps\\" in exe.lower():
        return "falta", ""
    cod, linha = _versao(exe, "python")
    if cod != 0 or not linha.startswith("Python 3"):
        return "falta", ""
    aqui = shutil.which("python3")
    if not aqui or "\\windowsapps\\" in aqui.lower():
        return "reabrir", f"{linha} · {exe}"
    return "ok", f"{linha} · {exe}"


def cmd_python3(a):
    """Windows: cria o python3.exe ao lado do python.exe e põe a pasta dele na frente do PATH do usuário
    (antes do atalho da Microsoft Store). Não baixa nada e não pede administrador."""
    if not WINDOWS:
        print("O comando `python3` é só do Windows: no Mac o python3 já existe.")
        return 0
    if python3_no_windows()[0] in ("ok", "reabrir"):
        print("  ok     o comando python3 já existe")
        return 0
    real = Path(getattr(sys, "_base_executable", "") or sys.executable).resolve()
    if "windowsapps" in str(real).lower() or real.name.lower() != "python.exe":
        print(f"  falta  este Python ({real}) não serve para criar o python3. Instale o Python pela linha do winget que o `ferramentas` mostra.")
        return 1
    alvo = real.with_name("python3.exe")
    try:
        if not alvo.exists():
            shutil.copy2(real, alvo)
    except OSError:
        # O Python só do usuário tem de ser de outra versão: com a mesma versão já instalada para todos (ex.: 3.12 em
        # C:\Program Files), o instalador do Python atualiza a do sistema ou falha com 1603 / 0x80070643 "Failed to
        # configure per-user MSI package" (ticket #2086, 02/12/2026).
        do_sistema = _numero(_versao(str(real), "python")[1])[:2]
        menor = 12 if do_sistema == (3, 13) else 13   # sem saber a do sistema, 3.13: a que a instalação põe é a 3.12
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "Programs" / "Python"
        achados = sorted((x for x in base.glob("Python3*/python.exe") if x.resolve() != real),
                         key=lambda x: (x.parent.name.endswith("-32"), x.parent.name))
        print(f"  falta  este Python está numa pasta do sistema ({real.parent}) e não posso gravar lá sem administrador.")
        if achados:
            print("         Este computador já tem um Python só do seu usuário. Rode este comando com ele (não precisa fechar o terminal; no Bash, sem o &):")
        else:
            versao = ".".join(map(str, do_sistema)) if do_sistema != (0, 0) else "do sistema"
            print(f"         Instale um Python 3.{menor} só para o seu usuário (não pede administrador). Precisa ser outra versão, não a {versao}:")
            print("         o Windows não aceita a mesma versão instalada duas vezes, uma para todos e outra só para você.")
            print(f"           winget install --id Python.Python.3.{menor} -e --source winget --scope user --accept-source-agreements --accept-package-agreements")
            print(f"         (se o winget não funciona neste computador: o Python 3.{menor} do python.org, na skill, passo 0, \"o winget não funciona\")")
            print("         Depois rode este comando de novo com o Python novo, pelo endereço completo dele (não precisa fechar o terminal; no Bash, sem o &):")
        novo = posix(achados[0]) if achados else posix(base / f"Python3{menor}" / "python.exe")
        print(f'           & "{novo}" {I} python3')
        return 1
    import winreg
    pastas = [str(real.parent), str(real.parent / "Scripts")]
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_READ | winreg.KEY_SET_VALUE) as k:
            try:
                valor, tipo = winreg.QueryValueEx(k, "Path")
            except FileNotFoundError:
                valor, tipo = "", winreg.REG_EXPAND_SZ
            partes = [x for x in valor.split(";") if x]
            baixo = [os.path.expandvars(x).rstrip("\\").lower() for x in partes]
            novas = [x for x in pastas if x.rstrip("\\").lower() not in baixo]
            if novas or baixo[:1] != [pastas[0].lower()]:
                resto = [x for x in partes if os.path.expandvars(x).rstrip("\\").lower() not in [y.lower() for y in pastas]]
                winreg.SetValueEx(k, "Path", 0, tipo, ";".join(pastas + resto))
        try:   # avisa o Windows de que o PATH mudou, para o próximo terminal já nascer com ele
            import ctypes
            ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, "Environment", 0x0002, 5000, ctypes.byref(ctypes.c_ulong()))
        except Exception:
            pass
    except OSError as e:
        print(f"  falta  criei {alvo}, mas não consegui ajustar o PATH do usuário: {e}. É caso de suporte ({ONDE_SUPORTE}).")
        return 1
    print(f"  ok     criei {alvo} e pus a pasta dele na frente do PATH do usuário")
    print("         siga a instalação nesta mesma conversa, chamando o instalar.py como até aqui (o nome python3 só vale num terminal aberto depois):")
    print(f"           {motor()} <comando>")
    return 0


def como_instalar(nome):
    _, rot, _, _, formula, winget = next(f for f in FERRAMENTAS if f[0] == nome)
    if nome == "claude":
        return "irm https://claude.ai/install.ps1 | iex" if WINDOWS else "curl -fsSL https://claude.ai/install.sh | bash"
    if WINDOWS:
        escopo = " --scope user" if nome == "python" else ""
        return f"winget install --id {winget} -e --source winget{escopo} --accept-source-agreements --accept-package-agreements"
    if MAC:
        if usar_brew():
            return f"brew install {formula}"
        return f"{motor()} instalar {nome}"
    if nome == "node":   # Linux: o Node do apt é antigo (18 no Ubuntu 24.04)
        return "instale o Node 22 pelo nvm (github.com/nvm-sh/nvm), sem senha: o Node do apt é antigo demais"
    return f"instale {rot} pelo gerenciador de pacotes do seu sistema"


def cmd_ferramentas(a):
    faltam = 0
    winget_mostrado = False
    print("Ferramentas do Agency Machine:")
    for nome, rot, para, obrig, _, _ in FERRAMENTAS:
        est, det = situacao(nome)
        if est == "ok":
            print(f"  ok     {rot} · {det}")
            continue
        if est == "antigo":
            print(f"  aviso  {rot} · {det}")
            print(f"           atualizar: {como_instalar(nome)}")
            winget_mostrado = winget_mostrado or WINDOWS
            continue
        marca = "falta " if obrig else "aviso "
        faltam += 1 if obrig else 0
        if est == "reabrir":
            print(f"  {marca} {rot} · {det}")
            print("           feche o Claude (/exit), feche e abra o terminal e abra o claude de novo")
        elif est == "path":
            print(f"  {marca} {rot} · {det}")
            if MAC and "/.local/bin/" in det:
                print(f"           rode: {motor()} caminho  (põe essa pasta no PATH) e rode `ferramentas` de novo")
            elif WINDOWS and nome == "claude" and "\\.local\\bin\\" in det.lower():
                print(f"           rode: {motor()} caminho  (põe essa pasta no PATH do usuário)")
            else:
                print("           feche e abra o terminal; se continuar, é o PATH do usuário que não tem a pasta acima")
        else:
            print(f"  {marca} {rot} ({para}){' · ' + det if det else ''}")
            print(f"           instalar: {como_instalar(nome)}")
            winget_mostrado = winget_mostrado or (WINDOWS and nome != "claude")
    if WINDOWS:
        est, det = python3_no_windows()
        if est == "ok":
            print(f"  ok     comando python3 · {det}")
        else:
            faltam += 1
            if est == "reabrir":
                print(f"  falta  comando python3 · {det}, mas este terminal ainda não enxerga")
                print("           feche o Claude (/exit), feche e abra o terminal e abra o claude de novo")
            else:
                print("  falta  comando python3 (as skills chamam o Python por esse nome)")
                print(f"           rode: {motor()} python3")
    if winget_mostrado and not shutil.which("winget"):
        print("  (este terminal não acha o `winget`: antes de rodar as linhas acima, siga \"O winget não existe\" em \"Deu errado\", na skill)")
    if winget_mostrado:
        print("  (se uma linha do winget falhar em poucos segundos com um código de saída, em inglês \"Installer failed with exit code\",")
        print("   e a pergunta de permissão não aparecer na tela, não repita igual: veja \"O winget falhou sem a pergunta de permissão\" na skill)")
        print(f"  (se o winget não funciona neste computador, com o erro 0x8a15000f ou sem administrador: {', '.join(WINDOWS_SEM_WINGET)}")
        print(f"   instalam sem ele, na pasta do usuário: {motor()} instalar <nomes>; veja \"O winget não funciona\" na skill)")
    if MAC and not usar_brew():
        print("  (" + ("Mac Intel: o Homebrew não tem mais pacote pronto para ele, então " if tem_brew() else "este Mac não tem Homebrew: ")
              + "o comando acima instala na pasta do usuário, sem senha)")
    trava = [p for p in (settings_geral(), *settings_gerenciados()) if p.is_file() and _permissoes(p).get(TRAVA) is True]
    if trava:
        print(f"  aviso  trava de leitura do Claude Code ligada ({', '.join(posix(p) for p in trava)}): a pasta da mídia vai precisar ser liberada. "
              "Nada a fazer agora: o passo 5 (preparar) trata disso")
    print(f"FERRAMENTAS: {'tudo instalado' if not faltam else str(faltam) + ' para instalar'}")
    return 0


# ───────────────────────── instalar (macOS, sem senha) ─────────────────────────

def _abrir(req, tempo):
    """urlopen que não para no primeiro certificado recusado: o Python do python.org no Mac vem sem os certificados
    do sistema, e o Python 3.13+ recusa o certificado de antivírus que confere a conexão. Tenta os contextos de
    `contextos_ssl_extra`, sempre conferindo o certificado."""
    import ssl
    try:
        return urllib.request.urlopen(req, timeout=tempo)
    except urllib.error.URLError as e:
        if not isinstance(getattr(e, "reason", None), ssl.SSLCertVerificationError):
            raise
        erro = e
    for ctx in contextos_ssl_extra():
        try:
            return urllib.request.urlopen(req, timeout=tempo, context=ctx)
        except urllib.error.URLError as e:
            if not isinstance(getattr(e, "reason", None), ssl.SSLCertVerificationError):
                raise
            erro = e
    raise erro


def _baixar(url, sha, destino):
    for tentativa in (1, 2, 3):
        try:
            print(f"  baixando {url} (tentativa {tentativa})", flush=True)
            req = urllib.request.Request(url, headers={"User-Agent": "agency-machine-instalar"})
            with _abrir(req, 120) as r, open(destino, "wb") as f:
                shutil.copyfileobj(r, f)
            break
        except (OSError, http.client.HTTPException) as e:
            erro = e
    else:
        print(f"  não consegui baixar: {erro}")
        return False
    h = hashlib.sha256()
    with open(destino, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    if h.hexdigest() != sha:
        print("  o arquivo baixado não confere com o original (sha256). Não instalei.")
        Path(destino).unlink()
        return False
    return True


def _instalar_local(nome):
    arq = "arm64" if platform.machine() == "arm64" else "x64"
    local = Path.home() / ".local"
    bin_ = local / "bin"
    bin_.mkdir(parents=True, exist_ok=True)
    if nome in ("git", "python"):
        if rodar(["xcode-select", "-p"], 10)[0] == 0:
            return True
        rodar(["xcode-select", "--install"], 20)
        print('  Abri a janela da Apple "Ferramentas de Linha de Comando": clique em Instalar, aceite e espere (5 a 15 minutos, sem senha).')
        print("  Quando a janela terminar, rode `ferramentas` de novo.")
        return None
    with tempfile.TemporaryDirectory(prefix="agency-machine-") as t:
        t = Path(t)
        if nome == "node":
            v = FIXOS["node"]["v"]; pasta = f"node-v{v}-darwin-{arq}"
            if not _baixar(f"https://nodejs.org/dist/v{v}/{pasta}.tar.gz", FIXOS["node"]["sha"][arq], t / "node.tgz"):
                return False
            if rodar(["tar", "-xzf", str(t / "node.tgz"), "-C", str(local)], 300)[0] != 0:
                return False
            for b in ("node", "npm", "npx", "corepack"):
                alvo = bin_ / b
                if alvo.is_symlink():
                    alvo.unlink()
                if not alvo.exists():
                    alvo.symlink_to(local / pasta / "bin" / b)
        elif nome == "gh":
            v = FIXOS["gh"]["v"]; pasta = f"gh_{v}_macOS_{'arm64' if arq == 'arm64' else 'amd64'}"
            if not _baixar(f"https://github.com/cli/cli/releases/download/v{v}/{pasta}.zip", FIXOS["gh"]["sha"][arq], t / "gh.zip"):
                return False
            if rodar(["unzip", "-q", "-o", str(t / "gh.zip"), "-d", str(t)], 120)[0] != 0:
                return False
            shutil.copy2(t / pasta / "bin" / "gh", bin_ / "gh")
            (bin_ / "gh").chmod(0o755)
        elif nome == "uv":
            v = FIXOS["uv"]["v"]; pasta = f"uv-{'aarch64' if arq == 'arm64' else 'x86_64'}-apple-darwin"
            if not _baixar(f"https://github.com/astral-sh/uv/releases/download/{v}/{pasta}.tar.gz", FIXOS["uv"]["sha"][arq], t / "uv.tgz"):
                return False
            if rodar(["tar", "-xzf", str(t / "uv.tgz"), "-C", str(t)], 120)[0] != 0:
                return False
            for b in ("uv", "uvx"):
                shutil.copy2(t / pasta / b, bin_ / b)
                (bin_ / b).chmod(0o755)
        elif nome == "ffmpeg":
            for b in ("ffmpeg", "ffprobe"):
                v = FIXOS[b]["v"]
                if not _baixar(f"https://github.com/eugeneware/ffmpeg-static/releases/download/{v}/{b}-darwin-{arq}.gz", FIXOS[b]["sha"][arq], t / f"{b}.gz"):
                    return False
                with gzip.open(t / f"{b}.gz", "rb") as origem, open(bin_ / b, "wb") as destino:
                    shutil.copyfileobj(origem, destino)
                (bin_ / b).chmod(0o755)
        else:
            return False
    return True


def _extrair_ffmpeg(zip_, passagem):
    """Tira do zip só o ffmpeg.exe e o ffprobe.exe (pasta bin) e grava na pasta `passagem`. Devolve os nomes gravados."""
    import zipfile
    passagem = Path(passagem)
    passagem.mkdir(parents=True, exist_ok=True)
    feitos = []
    with zipfile.ZipFile(zip_) as z:
        for info in z.infolist():
            partes = info.filename.replace("\\", "/").split("/")
            nome = partes[-1].lower()
            if info.is_dir() or nome not in ("ffmpeg.exe", "ffprobe.exe") or len(partes) < 2 or partes[-2].lower() != "bin" or nome in feitos:
                continue
            with z.open(info) as origem, open(passagem / nome, "wb") as f:
                shutil.copyfileobj(origem, f)
            feitos.append(nome)
    return sorted(feitos)


def _instalar_ffmpeg_windows():
    """ffmpeg e ffprobe na pasta do usuário (.local\\bin, a mesma do Claude Code), sem winget e sem administrador."""
    v = FFMPEG_WINDOWS["v"]
    destino = Path.home() / ".local" / "bin"
    with tempfile.TemporaryDirectory(prefix="agency-machine-") as t:
        zip_ = Path(t) / "ffmpeg.zip"
        print("  o arquivo tem cerca de 260 MB: pode levar alguns minutos.", flush=True)
        if not _baixar(FFMPEG_WINDOWS["url"].format(v=v), FFMPEG_WINDOWS["sha"], zip_):
            return False
        passagem = Path(t) / "bin"
        try:
            feitos = _extrair_ffmpeg(zip_, passagem)
        except Exception as e:   # zip inválido (zipfile.BadZipFile) ou disco cheio
            print(f"  não consegui abrir o arquivo baixado: {e}")
            return False
        if feitos != ["ffmpeg.exe", "ffprobe.exe"]:
            print("  o arquivo baixado não tem o ffmpeg.exe e o ffprobe.exe onde eu esperava. Não instalei.")
            return False
        try:   # só agora mexe na pasta do usuário, com as duas peças conferidas
            destino.mkdir(parents=True, exist_ok=True)
            for nome in feitos:
                os.replace(passagem / nome, destino / nome) if _mesmo_disco(passagem, destino) else shutil.copy2(passagem / nome, destino / nome)
        except OSError as e:
            print(f"  não consegui gravar em {destino}: {e}")
            print("  se há um ffmpeg aberto (um vídeo sendo montado), feche e rode de novo.")
            return False
    try:
        if _path_do_usuario_windows(destino) == "pus":
            print(f"  pus {destino} no PATH do usuário")
    except OSError as e:
        print(f"  o ffmpeg ficou em {destino}, mas não consegui ajustar o PATH do usuário: {e}")
        return False
    return True


def _arq_windows():
    """x64 ou arm64. O Python x64 rodando num Windows ARM (emulado) vê AMD64 em platform.machine(): o Windows diz a
    verdade em PROCESSOR_ARCHITEW6432 / PROCESSOR_ARCHITECTURE. Na dúvida, x64 (o Windows ARM também roda x64)."""
    for var in ("PROCESSOR_ARCHITEW6432", "PROCESSOR_ARCHITECTURE"):
        if os.environ.get(var, "").upper() == "ARM64":
            return "arm64"
    return "arm64" if platform.machine().upper() == "ARM64" else "x64"


def _extrair_zip(zip_, destino, pecas=None, raiz=None):
    """Extrai do zip, com o caminho conferido (nada sai de `destino`). `pecas`: só estes caminhos, gravados pelo nome
    na raiz de `destino`; `raiz`: só o que está dentro desta pasta do zip, sem ela no caminho. Devolve os nomes gravados."""
    import zipfile
    destino = Path(destino).resolve()
    destino.mkdir(parents=True, exist_ok=True)
    feitos = []
    with zipfile.ZipFile(zip_) as z:
        for info in z.infolist():
            nome = info.filename.replace("\\", "/")
            if pecas is not None:
                if nome not in pecas:
                    continue
                rel = nome.rsplit("/", 1)[-1]
            else:
                if raiz and not nome.startswith(raiz + "/"):
                    continue
                rel = nome[len(raiz) + 1:] if raiz else nome
            if not rel or info.is_dir():
                continue
            alvo = (destino / rel).resolve()
            if destino not in alvo.parents:
                raise ValueError(f"caminho fora da pasta no zip: {info.filename}")
            alvo.parent.mkdir(parents=True, exist_ok=True)
            with z.open(info) as origem, open(alvo, "wb") as f:
                shutil.copyfileobj(origem, f)
            feitos.append(rel)
    return sorted(feitos)


def _instalar_windows_zip(nome):
    """GitHub CLI, uv ou Node na pasta do usuário, sem winget e sem administrador. Só mexe na pasta do usuário depois
    de o zip baixado conferir pelo sha256 e de as peças saírem inteiras."""
    c = FIXOS_WINDOWS[nome]
    arq = _arq_windows()
    url = c["url"].format(v=c["v"], a=c["a"][arq])
    local = Path.home() / ".local"
    bin_ = local / "bin"
    pasta_zip = f"node-v{c['v']}-win-{c['a'][arq]}"
    if nome == "node" and _node_da_pasta_do_usuario():   # já baixado numa rodada anterior: só confere o PATH
        return _pasta_no_path(nome, local / pasta_zip)
    with tempfile.TemporaryDirectory(prefix="agency-machine-") as t:
        t = Path(t)
        if not _baixar(url, c["sha"][arq], t / f"{nome}.zip"):
            return False
        passagem = t / "pecas"
        try:
            if c["pecas"]:
                feitos = _extrair_zip(t / f"{nome}.zip", passagem, pecas=c["pecas"])
                ok = feitos == sorted(p.rsplit("/", 1)[-1] for p in c["pecas"])
            else:
                feitos = _extrair_zip(t / f"{nome}.zip", passagem, raiz=pasta_zip)
                ok = "node.exe" in feitos and "npm.cmd" in feitos
        except Exception as e:   # zip inválido, caminho fora da pasta ou disco cheio
            print(f"  não consegui abrir o arquivo baixado: {e}")
            return False
        if not ok:
            print(f"  o arquivo baixado não tem as peças do {nome} onde eu esperava. Não instalei.")
            return False
        try:   # só agora mexe na pasta do usuário
            if c["pecas"]:
                bin_.mkdir(parents=True, exist_ok=True)
                for p in feitos:
                    shutil.copy2(passagem / p, bin_ / p)
                pasta_path = bin_
            else:
                pasta_path = local / pasta_zip
                if pasta_path.exists():   # a nossa pasta, desta mesma versão, de uma tentativa anterior: troca inteira
                    shutil.rmtree(pasta_path)
                local.mkdir(parents=True, exist_ok=True)
                shutil.copytree(passagem, pasta_path)
        except OSError as e:
            print(f"  não consegui gravar na pasta do usuário: {e}")
            print(f"  se o {nome} está aberto (um vídeo sendo montado, um terminal usando ele), feche e rode de novo.")
            return False
    return _pasta_no_path(nome, pasta_path)


def _pasta_no_path(nome, pasta):
    """Põe a pasta da ferramenta no PATH do usuário; a do Node vai na frente (ganha de um Node antigo do usuário)."""
    try:
        if _path_do_usuario_windows(pasta, frente=(nome == "node")) == "pus":
            print(f"  pus {pasta} {'no começo do' if nome == 'node' else 'no'} PATH do usuário")
    except OSError as e:
        print(f"  o {nome} ficou em {pasta}, mas não consegui ajustar o PATH do usuário: {e}")
        return False
    return True


def _node_da_pasta_do_usuario():
    """O node.exe que o `instalar` põe na pasta do usuário, se ele existe e responde com a versão fixa. Senão, None."""
    c = FIXOS_WINDOWS["node"]
    exe = Path.home() / ".local" / f"node-v{c['v']}-win-{c['a'][_arq_windows()]}" / "node.exe"
    if not exe.is_file():
        return None
    cod, linha = _versao(str(exe), "node")
    return str(exe) if cod == 0 and linha.strip().lstrip("v") == c["v"] else None


def _instalar_windows(nomes):
    """O `instalar` do Windows: gh, node, uv e ffmpeg na pasta do usuário, sem winget e sem administrador."""
    outras = [n for n in nomes if n not in WINDOWS_SEM_WINGET]
    if outras:
        print(f"  não instalo por aqui no Windows: {', '.join(outras)}. Use as linhas do winget que o `ferramentas` mostra"
              " (o Python sem o winget está na skill, passo 0).")
    pedidas = [n for n in WINDOWS_SEM_WINGET if n in nomes]
    if not pedidas:
        print(f"  No Windows, o `instalar` instala sem o winget: {', '.join(WINDOWS_SEM_WINGET)}.")
        return 1
    falhas = []
    for nome in pedidas:
        rot = next(f[1] for f in FERRAMENTAS if f[0] == nome)
        if situacao(nome)[0] == "ok":
            print(f"  ok     {rot} já estava instalado")
            continue
        print(f"  instalando {rot} na pasta do usuário, sem winget e sem administrador…", flush=True)
        feito = _instalar_ffmpeg_windows() if nome == "ffmpeg" else _instalar_windows_zip(nome)
        enxergar_o_que_acabou_de_entrar()
        est = situacao(nome)[0]
        if feito and est in ("ok", "path", "reabrir"):
            print(f"  ok     {rot} instalado")
        elif feito and nome == "node" and _node_da_pasta_do_usuario():
            # o Node novo está na pasta do usuário e funciona, mas um Node mais antigo do sistema vem antes no PATH
            # (o PATH do sistema sempre vem antes do do usuário, e mudar o do sistema pede administrador)
            novo = f"Node {FIXOS_WINDOWS['node']['v']} instalado na pasta do usuário, mas um Node mais antigo, instalado para todos, vem antes no PATH"
            if est == "antigo":
                print(f"  aviso  {novo}. Só o editor de vídeo precisa do novo: siga a instalação.")
            else:
                print(f"  falta  {novo}, e ele é antigo demais para o Agency Machine. É caso de suporte ({ONDE_SUPORTE}).")
                falhas.append(nome)
        else:
            print(f"  falta  {rot} não instalou. Rode de novo; se repetir, é caso de suporte ({ONDE_SUPORTE}).")
            falhas.append(nome)
    return 1 if falhas else 0


def _mesmo_disco(a, b):
    return os.path.splitdrive(os.path.abspath(a))[0].lower() == os.path.splitdrive(os.path.abspath(b))[0].lower()


def _path_no_zshrc():
    linha = 'export PATH="$HOME/.local/bin:$PATH"'
    shell = Path(os.environ.get("SHELL") or "/bin/zsh").name
    rc = Path.home() / {"bash": ".bash_profile", "zsh": ".zshrc"}.get(shell, ".profile")
    txt = rc.read_text(encoding="utf-8", errors="replace") if rc.exists() else ""
    if linha not in txt:
        with open(rc, "a", encoding="utf-8") as f:
            f.write(("" if txt.endswith("\n") or not txt else "\n") + "\n# Agency Machine: ferramentas instaladas na pasta do usuário\n" + linha + "\n")
        print(f"  acrescentei a pasta ~/.local/bin ao PATH em {rc} (vale nos terminais abertos a partir de agora)")
    global _PATH_SHELL
    _PATH_SHELL = None   # o arquivo mudou: perguntar ao shell de novo


def _path_do_usuario_windows(pasta, frente=False):
    """Acrescenta a pasta ao PATH do usuário (registro), se ainda não está no PATH de um terminal novo; com `frente`,
    põe (ou move) a pasta para o começo do PATH do usuário, para ganhar de uma versão antiga do próprio usuário (o PATH
    do sistema continua vindo antes: sem administrador, não há como passar na frente dele).
    Devolve 'ja' | 'pus'. Não pede administrador e não mexe no PATH do sistema."""
    import winreg
    alvo = str(pasta).rstrip("\\").lower()
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_READ | winreg.KEY_SET_VALUE) as k:
        try:
            valor, tipo = winreg.QueryValueEx(k, "Path")
        except FileNotFoundError:
            valor, tipo = "", winreg.REG_EXPAND_SZ
        partes = [x for x in valor.split(";") if x]
        if frente:
            if partes and partes[0].rstrip("\\").lower() == alvo:
                return "ja"
            novo = [str(pasta)] + [x for x in partes if x.rstrip("\\").lower() != alvo]
        else:
            if alvo in [x.rstrip("\\").lower() for x in path_de_terminal_novo().split(";") if x]:
                return "ja"
            novo = partes + [str(pasta)]
        winreg.SetValueEx(k, "Path", 0, tipo, ";".join(novo))
    try:   # avisa o Windows de que o PATH mudou, para o próximo terminal já nascer com ele
        import ctypes
        ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, "Environment", 0x0002, 5000, ctypes.byref(ctypes.c_ulong()))
    except Exception:
        pass
    return "pus"


def cmd_caminho(a):
    if WINDOWS:
        pasta = CLAUDE_WINDOWS.parent
        if not CLAUDE_WINDOWS.is_file():
            print(f"  ok     nada a fazer: o Claude Code não está em {pasta}")
            return 0
        try:
            feito = _path_do_usuario_windows(pasta)
        except OSError as e:
            print(f"  falta  não consegui ajustar o PATH do usuário: {e}. É caso de suporte ({ONDE_SUPORTE}).")
            return 1
        if feito == "ja":
            print(f"  ok     {pasta} já está no PATH: digitar claude funciona nos terminais novos")
        else:
            print(f"  ok     pus {pasta} no PATH do usuário: digitar claude passa a funcionar nos terminais abertos a partir de agora")
        aqui = [x.rstrip("\\").lower() for x in path_de_terminal_novo().split(";") if x]
        if str(pasta).rstrip("\\").lower() not in aqui:
            print("  aviso  gravei, mas ao ler de volta a pasta não aparece no PATH do usuário. Diga isso ao suporte.")
        return 0
    if not MAC:
        print("O comando `caminho` é só do macOS e do Windows.")
        return 0
    _path_no_zshrc()
    print("  ok     ~/.local/bin está no PATH dos terminais novos (feche e abra o terminal)")
    return 0


def cmd_pasta(a):
    """Lê ou grava o ponteiro ~/.agency-machine/pasta.txt (a pasta do Agency Machine neste computador)."""
    arq = casa_base() / "pasta.txt"
    if a.gravar is not None:
        if not a.gravar.strip():
            print("  falta  faltou dizer a pasta: nada foi gravado")
            return 1
        alvo = Path(a.gravar).expanduser().resolve()
        if not alvo.is_dir():
            print(f"  falta  a pasta {alvo} não existe: nada foi gravado")
            return 1
        casa = casa_base().resolve()
        if alvo == casa or casa in alvo.parents or alvo in casa.parents:
            print(f"  falta  {alvo} não pode ser a pasta do Agency Machine (fica dentro de {casa}, ou o contrário): nada foi gravado")
            return 1
        if not (alvo / "CLAUDE.md").is_file() or not (alvo / ".claude" / "skills" / "instalar-agencia").is_dir():
            print(f"  falta  {alvo} não é uma pasta do Agency Machine (falta o CLAUDE.md ou a .claude/skills/instalar-agencia): nada foi gravado")
            return 1
        try:
            arq.parent.mkdir(parents=True, exist_ok=True)
            arq.write_text(str(alvo) + "\n", encoding="utf-8")
            lido = arq.read_text(encoding="utf-8-sig").strip()
        except OSError as e:
            print(f"  falta  não consegui gravar {arq}: {e}")
            return 1
        if lido != str(alvo):
            print(f"  falta  gravei, mas ao ler de volta veio diferente: {lido}")
            return 1
        print(f"  ok     pasta do Agency Machine anotada: {alvo}")
        return 0
    if not arq.is_file():
        print("PASTA: nenhuma anotada")
        return 0
    try:
        lido = arq.read_text(encoding="utf-8-sig").strip().strip("\ufeff\u200b").strip()
    except (OSError, UnicodeDecodeError):
        print("PASTA: nenhuma anotada (o arquivo antigo não pôde ser lido; ao gravar, ele é refeito)")
        return 0
    existe = bool(lido) and Path(lido).is_dir()
    print(f"PASTA: {lido}")
    print("EXISTE: sim" if existe else "EXISTE: não")
    return 0


def cmd_instalar(a):
    if WINDOWS:
        return _instalar_windows(a.nomes)
    if not MAC:
        print("O comando `instalar` é do macOS e do Windows.")
        return 0
    conhecidas = {f[0] for f in FERRAMENTAS}
    erros = 0
    for nome in a.nomes:
        if nome not in conhecidas or nome == "claude":
            print(f"  não instalo '{nome}' por aqui" + (": use a linha de instalação do Claude Code" if nome == "claude" else ""))
            erros += 1
            continue
        antes = situacao(nome)[0]
        if antes == "ok":
            print(f"  ok     {nome} já estava instalado")
            continue
        if usar_brew():
            formula = next(f[4] for f in FERRAMENTAS if f[0] == nome)
            print(f"  instalando {nome} pelo Homebrew…", flush=True)
            feito = rodar(["brew", "install", formula], 1500)[0] == 0
        else:
            print(f"  instalando {nome} na pasta do usuário (~/.local), sem senha…", flush=True)
            feito = _instalar_local(nome)
            if feito:
                _path_no_zshrc()
        if feito is None:
            continue
        est = situacao(nome)[0]
        if feito and est in ("ok", "path", "reabrir"):
            print(f"  ok     {nome} instalado")
        elif feito and est == "antigo":
            print(f"  aviso  instalei o {nome} novo, mas este computador acha antes o antigo ({situacao(nome)[1]}).")
            print("           atualize esse (quem usa o nvm: nvm install 22 && nvm alias default 22) e rode `ferramentas` de novo")
        elif antes == "antigo":   # o Node antigo segue funcionando: só o editor de vídeo fica para depois
            print(f"  aviso  não consegui atualizar o {nome}. A instalação segue com o que existe; o editor de vídeo fica para depois.")
        else:
            print(f"  falta  {nome} não instalou. Rode de novo; se repetir, é caso de suporte ({ONDE_SUPORTE}).")
            erros += 1
    return 1 if erros else 0


# ───────────────────────── direito de uso ─────────────────────────

def arquivo_da_compra():
    return casa_base() / "license.json"


def estado_do_github():
    """('ok', login) · ('sem-gh', '') · ('sem-login', '') · ('sem-internet', '') · ('sem-acesso', login)"""
    gh = shutil.which("gh", path=path_de_terminal_novo()) or shutil.which("gh")
    if not gh:
        return "sem-gh", ""
    cod, login, err = rodar([gh, "api", "user", "--jq", ".login"], 40)
    if cod != 0 or not login:
        rede = re.search(r"connect|dial tcp|timeout|no such host|network|proxy", err, re.I)
        return ("sem-internet" if rede else "sem-login"), ""
    cod, _, err = rodar([gh, "api", f"repos/{REPO}", "--jq", ".full_name"], 40)
    if cod == 0:
        return "ok", login
    if re.search(r"connect|dial tcp|timeout|no such host|network|proxy", err, re.I):
        return "sem-internet", login
    return "sem-acesso", login


def dono_conhecido(cofre):
    d = ler_json(arquivo_da_compra(), {}) or {}
    if d.get("dono"):
        return d["dono"]
    loc = cofre / "CLAUDE.local.md"
    if loc.exists():
        m = re.search(r"^- Dono: (.+)$", loc.read_text(encoding="utf-8"), re.M)
        if m:
            return m.group(1).strip()
    return ""


def gravar_compra(cofre, login, dono=None):
    p = arquivo_da_compra()
    d = ler_json(p, {}) or {}
    d.setdefault("formato", 1)
    d.setdefault("instalado_em", agora())
    d.update({"github_user": login, "repositorio": REPO, "conferido_em": agora(), "acesso": "ok",
              "instalado_por": "instalar-agencia"})   # é esta marca que faz o registro valer: só a instalação, com acesso, grava
    d.pop("fim_avisado", None)   # instalação nova ou conserto: a próxima conferência avisa o fim de novo
    if versao_do(cofre):
        d["versao"] = versao_do(cofre)
    dono = dono or d.get("dono") or dono_conhecido(cofre)
    if dono:
        d["dono"] = dono
    gravar_json(p, d)
    return p


def anotar_registro(reg, maquina):
    """Guarda no registro de instalação o código do computador e se o registro do nosso lado ficou por fazer."""
    p = arquivo_da_compra()
    d = ler_json(p, {}) or {}
    if not d:
        return
    d["computador"] = maquina
    d["registro"] = "ok" if reg in ("registered", "known") else ("pendente" if reg == "indisponivel" else reg)
    gravar_json(p, d)


def cmd_direito(a):
    cofre = achar_cofre(a.cofre)
    est, login = estado_do_github()
    if est == "ok":
        p = gravar_compra(cofre, login)
        print(f"DIREITO: ok · conta do GitHub: {login} · acesso ao repositório confirmado · registro em {posix(p)}")
        if not instalado(cofre):
            print("  Próximo passo: instalar.py produto (baixa o Agency Machine do repositório para esta pasta).")
        return 0
    return dizer_sem_direito(est, login)


def dizer_sem_direito(est, login):
    if est == "sem-gh":
        print("DIREITO: falta o GitHub CLI (rode `ferramentas` e instale o que falta).")
    elif est == "sem-login":
        print("DIREITO: falta o login do GitHub. Rode os dois comandos abaixo; o primeiro abre o navegador e a pessoa só autoriza:")
        print(f"  {motor()} rodar -- gh auth login --hostname github.com --git-protocol https --web")
        print(f"  {motor()} rodar -- gh auth setup-git")
    elif est == "sem-internet":
        print("DIREITO: não consegui falar com o GitHub (internet ou bloqueio de rede). Nada foi alterado. Tente de novo.")
    else:
        print(f"DIREITO: a conta do GitHub {login} ainda não tem acesso ao Agency Machine.")
        print(f"  Já comprou: envie o seu usuário do GitHub ({login}) {ONDE_FORMULARIO}, aceite o convite que chega por e-mail e rode de novo.")
        print(f"  Ainda não comprou: {ONDE_ADQUIRIR}.")
        print("  A instalação para aqui: sem o acesso confirmado ela não é concluída.")
    return 1


# ───────────────────────── registro do computador ─────────────────────────

def codigo_do_computador():
    """Código estável deste computador, embaralhado (sha256): igual a cada reinstalação, não diz de quem é nem que máquina é."""
    bruto = ""
    try:
        if WINDOWS:
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography", 0,
                                winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
                bruto = str(winreg.QueryValueEx(k, "MachineGuid")[0])
        elif MAC:
            _, out, _ = rodar(["/usr/sbin/ioreg", "-rd1", "-c", "IOPlatformExpertDevice"], 15)   # caminho inteiro: não depende do PATH
            m = re.search(r'"IOPlatformUUID"\s*=\s*"([^"]+)"', out)
            bruto = m.group(1) if m else ""
        else:
            bruto = Path("/etc/machine-id").read_text(encoding="utf-8").strip()
    except Exception:
        bruto = ""
    if not bruto.strip():
        # Último recurso: um identificador sorteado uma vez e guardado na pasta do usuário (o endereço da placa de rede
        # muda de uma execução para outra em algumas máquinas, e um código instável contaria como computador novo).
        import uuid
        guardado = casa_base() / "computador.id"
        try:
            bruto = guardado.read_text(encoding="utf-8").strip()
        except OSError:
            bruto = ""
        if not bruto:
            bruto = "sorteado-" + uuid.uuid4().hex
            try:
                guardado.parent.mkdir(parents=True, exist_ok=True)
                guardado.write_text(bruto + "\n", encoding="utf-8")
            except OSError:
                pass
    return hashlib.sha256(("agency-machine-v1:" + bruto.strip().lower()).encode("utf-8")).hexdigest()


def registrar_computador(login, versao="", etapa="", tempo=10):
    """Registra (conta do GitHub, computador) do nosso lado, antes de baixar o produto.
    etapa: "" (começo: conta a instalação) · "downloaded" (grava a versão que desceu) · "done" (a conferência final passou).
    As chamadas com etapa não contam como instalação nova.
    Devolve (código, computador): 'registered' | 'known' | 'limit' | 'no_access' | 'invalid' | 'indisponivel'."""
    maquina = codigo_do_computador()
    if os.environ.get("AGENCY_MACHINE_REGISTRO_TESTE"):   # só para teste: finge a resposta, sem rede
        return os.environ["AGENCY_MACHINE_REGISTRO_TESTE"], maquina
    corpo = json.dumps({"login": login, "machine": maquina, "os": f"{platform.system()} {platform.release()}"[:60],
                        "version": versao or "", **({"stage": etapa} if etapa else {})}).encode("utf-8")
    try:
        req = urllib.request.Request(REGISTRO_URL, data=corpo, method="POST",
                                     headers={"content-type": "application/json", "user-agent": "agency-machine-instalador"})
        try:
            with _abrir(req, tempo) as resp:
                dados = resp.read()
        except urllib.error.HTTPError as e:   # resposta com erro pode trazer o código no corpo
            if e.code >= 500:
                return "indisponivel", maquina
            dados = e.read()
        cod = (json.loads(dados.decode("utf-8")) or {}).get("code")
        return (cod if cod in ("registered", "known", "limit", "no_access", "invalid") else "indisponivel"), maquina
    except Exception:   # sem internet, nosso lado fora do ar, resposta estranha: a instalação não para por isso
        return "indisponivel", maquina


# ───────────────────────── produto (a primeira instalação e o conserto) ─────────────────────────

def _sha(caminho):
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def _git(*args, cwd=None):
    """O Git sem nenhuma pergunta na tela e, no GitHub, com a mesma conta que o `gh` conferiu."""
    git = shutil.which("git", path=path_de_terminal_novo()) or shutil.which("git")
    if not git:
        return 127, "", "sem git"
    conta = []
    gh = shutil.which("gh", path=path_de_terminal_novo()) or shutil.which("gh")
    if gh:   # ignora o guarda-senhas da máquina (pode ter outra conta, ou abrir janela) e usa o login do gh
        conta = ["-c", "credential.https://github.com.helper=", "-c", f'credential.https://github.com.helper=!"{posix(gh)}" auth git-credential']
    amb = dict(os.environ, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never")

    def uma(extra):
        try:
            r = subprocess.run([git, "-c", "core.autocrlf=false", "-c", "core.longpaths=true", "-c", "core.quotepath=off", *extra, *conta, *args],
                               cwd=cwd, capture_output=True, timeout=900, stdin=subprocess.DEVNULL, env=amb)
            return r.returncode, r.stdout.decode("utf-8", "replace"), r.stderr.decode("utf-8", "replace")
        except (OSError, subprocess.TimeoutExpired) as e:
            return 1, "", str(e)

    res = uma([])
    for extra in tentativas_git_windows(res[0], res[2]):
        res = uma(extra)
        if res[0] == 0 or not ERRO_REVOGACAO.search(res[2]):
            break
    return res


def _caminho_seguro(rel):
    partes = rel.split("/")
    return bool(rel) and not rel.startswith("/") and "\\" not in rel and ":" not in rel and all(x not in ("", ".", "..") for x in partes) \
        and partes[0] != ".git"


def _semente(rel):
    return any(rel == s or (s.endswith("/") and rel.startswith(s)) for s in SEMENTES)


def _sem_marca(dados):
    return re.sub(rb"^> Licenciado para a conta do GitHub: [A-Za-z0-9_-]{1,39}\r?\n", b"", dados, count=1, flags=re.M)


def cmd_produto(a):
    """Baixa o produto do repositório para fora da pasta, confere cada arquivo pela lista dele e só então põe na pasta.
    Sem o acesso confirmado, não baixa nada."""
    import unicodedata
    cofre = achar_cofre(a.cofre)
    est, login = estado_do_github()
    if est != "ok":
        dizer_sem_direito(est, login)
        print("PRODUTO: nada foi baixado. O produto só desce com o acesso confirmado.")
        return 1
    versao_antes = versao_do(cofre)   # vazia na primeira instalação: o produto ainda não desceu
    reg, maquina = registrar_computador(login, versao_antes)
    if reg == "limit":
        print(f"PRODUTO: a instalação com a conta {login} não pode ser feita neste computador. Nada foi baixado.")
        print(f"  Fale com o suporte, informando a sua conta do GitHub ({login}): {ONDE_SUPORTE}")
        return 1
    # 'no_access' e 'invalid' não param: quem responde pelo acesso é o GitHub, que acabou de confirmar. Fica anotado para o suporte.
    gravar_compra(cofre, login)
    anotar_registro(reg, maquina)

    base = casa_base()
    pasta = base / "produto"
    if cofre == pasta or cofre in pasta.parents or pasta in cofre.parents:
        sys.exit("PAREI: a pasta do Agency Machine não pode ficar dentro de ~/.agency-machine (nem o contrário). Mude a pasta de lugar e rode de novo.")
    base.mkdir(parents=True, exist_ok=True)
    origem = a.origem or os.environ.get("AGENCY_MACHINE_ORIGEM") or f"https://github.com/{REPO}.git"   # a variável é só para teste
    quando = datetime.datetime.now().strftime("%Y-%m-%d-%H%M%S")

    def clonar():
        if pasta.exists() and any(pasta.iterdir()):
            return 1, "", f"a pasta {posix(pasta)} existe e não é um download do produto"
        return _git("clone", "--quiet", "--depth=1", "--no-checkout", origem, str(pasta))   # só a ponta: o histórico do repositório não desce

    if (pasta / ".git").is_dir():
        _git("remote", "set-url", "origin", origem, cwd=pasta)
        cod, _, err = _git("fetch", "--quiet", "--depth=1", "--tags", "--force", "origin", cwd=pasta)
        if cod != 0 and _git("rev-parse", "--verify", "--quiet", "origin/HEAD", cwd=pasta)[0] != 0:
            # download anterior interrompido no meio: sai do caminho (nada se apaga) e baixa de novo
            try:
                pasta.rename(base / f"produto-incompleto-{quando}")
                cod, _, err = clonar()
            except OSError as e:
                cod, err = 1, str(e)
    else:
        cod, _, err = clonar()
    if cod != 0:
        print("PRODUTO: não consegui baixar do GitHub. Nada foi alterado nesta pasta.")
        print("  Confira a internet e rode de novo. Se repetir, rode `instalar.py rodar -- gh auth status` para ver se o login do GitHub continua feito.")
        print(f"  Resposta do Git: {err.strip()[:400]}")
        return 1
    _git("remote", "set-head", "origin", "--auto", cwd=pasta)   # o ramo principal de lá pode ter mudado desde o primeiro download
    ref = a.ref or "origin/HEAD"
    cod, _, err = _git("checkout", "--quiet", "--force", "--detach", ref, cwd=pasta)
    if cod != 0 and not a.ref:
        cod, _, err = _git("checkout", "--quiet", "--force", "--detach", "origin/main", cwd=pasta)
    if cod != 0:
        print(f"PRODUTO: não achei a versão pedida ({ref}). Nada foi alterado nesta pasta. Resposta do Git: {err.strip()[:300]}")
        return 1

    m = ler_json(pasta / "_Sistema" / "manifesto.json") or {}
    versao, lista = m.get("versao"), m.get("arquivos")
    if not isinstance(versao, str) or not isinstance(lista, dict) or not lista:
        print("PRODUTO: o que baixei não traz a lista de arquivos do produto. Nada foi alterado nesta pasta. Tente de novo; se repetir, avise o suporte.")
        return 1
    lista = {unicodedata.normalize("NFC", k): v for k, v in lista.items()}
    ruins = [rel for rel, soma in lista.items()
             if not _caminho_seguro(rel) or _semente(rel) or rel == MANIFESTO
             or not (pasta / rel).is_file() or _sha(pasta / rel) != soma]
    if ruins:
        print(f"PRODUTO: o que baixei não confere com a lista dele ({len(ruins)} arquivo(s), o primeiro: {ruins[0]}). "
              "Nada foi alterado nesta pasta. Tente de novo; se repetir, avise o suporte.")
        return 1
    cod, out, _ = _git("ls-files", "-z", cwd=pasta)
    sementes = sorted(unicodedata.normalize("NFC", c) for c in out.split("\0") if c) if cod == 0 else []
    sementes = [c for c in sementes if _semente(c) and _caminho_seguro(c) and c not in lista and (pasta / c).is_file()]

    # Primeira instalação (pasta do zip de partida) ou conserto de uma pasta já instalada?
    tinha_lista = instalado(cofre)
    em_curso = cofre / "_Sistema" / ".instalando"   # fica na própria pasta enquanto a primeira instalação não termina: rodar de novo retoma, mesmo se a pasta mudar de lugar
    try:
        de_partida = "ainda não está instalada" in (cofre / "CLAUDE.md").read_text(encoding="utf-8", errors="replace")[:600]
    except OSError:
        de_partida = False
    # A lista de produto entra por último: com ela na pasta, a primeira instalação já terminou, mesmo que o marcador tenha sobrado.
    partida = not tinha_lista and (em_curso.is_file() or de_partida or not (cofre / ".claude" / "agents").is_dir())
    v_inst = versao_do(cofre)
    lista_inst = (ler_json(cofre / "_Sistema" / "manifesto.json") or {}).get("arquivos") or {}
    outra_versao = not partida and tinha_lista and v_inst != versao   # o repositório já está numa versão mais nova que a da pasta
    guarda = base / "copias" / f"{quando}-instalacao"
    postos = trocados = iguais = semeados = 0
    diferentes, da_nova = [], []

    def por(origem_arq, alvo):
        alvo.parent.mkdir(parents=True, exist_ok=True)
        tmp = alvo.with_name(alvo.name + ".novo-am")
        shutil.copyfile(origem_arq, tmp)
        os.replace(tmp, alvo)

    try:
        if partida:
            em_curso.parent.mkdir(parents=True, exist_ok=True)
            em_curso.write_text(agora() + "\n", encoding="utf-8")
        for rel, soma in sorted(lista.items()):
            alvo = cofre / rel
            if alvo.is_file():
                atual = alvo.read_bytes()
                if hashlib.sha256(atual).hexdigest() == soma or hashlib.sha256(_sem_marca(atual)).hexdigest() == soma:
                    iguais += 1
                    continue
                if not partida:
                    diferentes.append(rel)   # pasta já instalada: o que está diferente fica como está (trocar é com a atualização)
                    continue
                (guarda / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(alvo, guarda / rel)
                trocados += 1
            elif outra_versao and lista_inst.get(rel) != soma:
                da_nova.append(rel)   # arquivo da versão nova: só entra pela atualização, com a lista dela
                continue
            else:
                postos += 1
            por(pasta / rel, alvo)
        if partida:   # moldes, exemplo, pastas do dono, ajustes do Obsidian: só na primeira instalação e só o que não existe
            for rel in sementes:
                if not (cofre / rel).exists():
                    por(pasta / rel, cofre / rel)
                    semeados += 1
        sem_lista = not partida and not tinha_lista   # pasta já instalada que perdeu a lista de produto
        if partida or (sem_lista and not diferentes):   # a lista entra por último, e nunca troca a de uma pasta já instalada
            por(pasta / "_Sistema" / "manifesto.json", cofre / MANIFESTO)
    except OSError as e:
        print(f"PRODUTO: parei no meio da cópia ({type(e).__name__}: {e}).")
        print("  Nada foi perdido. Feche programas que estejam com arquivos desta pasta abertos (Obsidian, sincronização de nuvem, antivírus) e rode de novo: ele continua de onde parou.")
        return 1
    gravar_compra(cofre, login)
    if em_curso.is_file() and instalado(cofre):
        try:
            em_curso.unlink()
        except OSError:
            pass
    faltam_da_instalada = [rel for rel in lista_inst if rel not in lista and not (cofre / rel).is_file()] if outra_versao else []

    atualizador = cofre / ".claude" / "skills" / "atualizar-agencia" / "scripts" / "atualizar.py"
    _, marca, _ = rodar([sys.executable, str(atualizador), "marcar", "--cofre", str(cofre)], 300)
    if partida:
        print(f"PRODUTO: Agency Machine {versao} instalado em {posix(cofre)}")
    else:
        print(f"PRODUTO: pasta já instalada (versão {v_inst or versao}) conferida em {posix(cofre)}")
    if not versao_antes and versao_do(cofre):
        # o primeiro registro saiu sem versão; repete com a que acabou de descer (o mesmo computador: não conta de novo).
        # A resposta não muda nada aqui: é só para o suporte saber que versão esta instalação baixou.
        reg2, _ = registrar_computador(login, versao_do(cofre), "downloaded")
        if reg2 != "indisponivel":
            anotar_registro(reg2, maquina)
    print(f"  conta do GitHub: {login} · arquivos do produto: {len(lista)} (novos {postos} · trocados {trocados} · já iguais {iguais}) · pastas e moldes seus: {semeados} arquivos novos")
    if marca.strip():
        print("  " + marca.strip().splitlines()[-1])
    if trocados:
        print(f"  o que veio no zip e foi trocado está guardado em {posix(guarda)}")
    if sem_lista and diferentes:
        print(f"  ATENÇÃO: esta pasta está sem a lista de arquivos do produto e tem {len(diferentes)} arquivo(s) diferentes dos publicados (o primeiro: {diferentes[0]}).")
        print(f"  Não gravei a lista, para não misturar versões. Não rode de novo: fale com o suporte ({ONDE_SUPORTE}).")
    elif outra_versao:
        print(f"  Há versão nova publicada ({versao}); esta pasta continua na {v_inst}. Repus só o que faltava da {v_inst}. Para receber a nova, diga: atualiza a agência.")
        if faltam_da_instalada:
            print(f"  {len(faltam_da_instalada)} arquivo(s) da {v_inst} não existem mais na versão publicada e não deu para repor; a atualização resolve. O primeiro: {faltam_da_instalada[0]}")
    elif diferentes:
        print(f"  {len(diferentes)} arquivo(s) do produto estão diferentes nesta pasta e ficaram como estão (para trocar, diga: atualiza a agência). O primeiro: {diferentes[0]}")
    print("  Próximo passo: instalar.py preparar --dono \"Nome Sobrenome\"")
    return 0


# ───────────────────────── preparar ─────────────────────────

def config_md(cofre):
    return cofre / "_Sistema" / "config.md"


def ler_chave(cofre, chaves):
    cfg = config_md(cofre)
    if cfg.exists():
        m = re.search(r"^\s*-?\s*(?:" + "|".join(chaves) + r")\s*:\s*`?([^`\n]+?)`?\s*$", cfg.read_text(encoding="utf-8"), re.M)
        if m:
            p = Path(m.group(1).strip()).expanduser()
            return p if p.is_absolute() else cofre / p
    return None


def mover(origem, destino, avisos):
    """Leva o conteúdo de origem para destino, item por item; nunca sobrescreve."""
    destino.mkdir(parents=True, exist_ok=True)
    for item in sorted(origem.iterdir()):
        alvo = destino / item.name
        if not alvo.exists():
            shutil.move(str(item), str(alvo))
        elif item.is_dir() and alvo.is_dir():
            mover(item, alvo, avisos)
            try:
                item.rmdir()
            except OSError:
                pass
        else:
            avisos.append(f"ficou no cofre (já existe na pasta da mídia): {item}")


def gravar_config(cofre, gemea):
    cfg = config_md(cofre)
    txt = cfg.read_text(encoding="utf-8") if cfg.exists() else "# Configuração do cofre\n"
    linha = f"midia_dir: {posix(gemea)}"
    if re.search(r"^\s*-?\s*midia_dir\s*:", txt, re.M):
        txt = re.sub(r"^\s*-?\s*midia_dir\s*:.*$", lambda m: linha, txt, count=1, flags=re.M)
    else:
        nota = ("\n> A mídia pesada mora na pasta de mídia, ao lado do cofre e fora do Obsidian. A linha abaixo diz onde. "
                "A linha gemea_dir é onde as skills guardam código, coletas, pacotes e caches.\n")
        txt = txt.rstrip("\n") + "\n" + nota + linha + "\n"
    if not re.search(r"^\s*-?\s*gemea_dir\s*:", txt, re.M):   # se a pessoa já escolheu outra pasta, fica a dela
        txt = re.sub(r"^(\s*-?\s*midia_dir\s*:.*)$", lambda m: m.group(1) + f"\ngemea_dir: {posix(gemea / PASTA_SISTEMA)}", txt, count=1, flags=re.M)
    # Banco premium (opcional): a linha fica gravada mesmo sem a pasta; o editor só o usa quando o catálogo existe.
    if not re.search(r"^\s*-?\s*banco_premium\s*:", txt, re.M):
        if re.search(r"^\s*-?\s*banco_midia\s*:", txt, re.M):
            txt = re.sub(r"^(\s*-?\s*banco_midia\s*:.*)$", lambda m: m.group(1) + f"\nbanco_premium: {BANCO_PREMIUM}", txt, count=1, flags=re.M)
        else:
            txt = txt.rstrip("\n") + f"\nbanco_premium: {BANCO_PREMIUM}\n"
    cfg.parent.mkdir(parents=True, exist_ok=True)
    cfg.write_text(txt, encoding="utf-8")


def ajustar_obsidian(cofre):
    p = cofre / ".obsidian" / "app.json"
    d = ler_json(p)
    if isinstance(d, dict) and str(d.get("attachmentFolderPath", "")).startswith(PADRAO_MIDIA):
        d["attachmentFolderPath"] = "00-Entrada/Anexos"
        (cofre / "00-Entrada" / "Anexos").mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def raiz_de_regra(pasta):
    """Caminho absoluto no formato das regras do Claude Code: //Users/x no Mac, //c/Users/x no Windows."""
    g = posix(pasta)
    m = re.match(r"^([A-Za-z]):/?(.*)$", g)
    if m:
        return f"//{m.group(1).lower()}/{m.group(2)}".rstrip("/")
    return "/" + g if g.startswith("/") else "//" + g


def gravar_settings_local(cofre, gemea):
    p = cofre / ".claude" / "settings.local.json"
    d = ler_json(p, {}) or {}
    perm = d.setdefault("permissions", {})
    extra = perm.setdefault("additionalDirectories", [])
    if posix(gemea) not in extra:
        extra.append(posix(gemea))
    raiz = raiz_de_regra(gemea)
    # Gravar na pasta da mídia é livre; a gravação original de uma peça (bruto/) pede o ok antes de ser alterada.
    # A gravação original (bruto/ da peça e o que o dono jogou na 00-Entrada) pede o ok antes de ser alterada.
    for lista, regra in (("allow", f"Edit({raiz}/**)"), ("ask", f"Edit({raiz}/**/bruto/**)"), ("ask", f"Edit({raiz}/00-Entrada/**)")):
        regras = perm.setdefault(lista, [])
        if regra not in regras:
            regras.append(regra)
    gravar_json(p, d)


def gravar_claude_local(cofre, gemea, dono, sistema=None):
    p = cofre / "CLAUDE.local.md"
    txt = p.read_text(encoding="utf-8") if p.exists() else (
        "# Desta máquina\n\n> Arquivo desta instalação: nome do dono, onde mora a mídia e as preferências de quem usa. "
        "É seu: nenhuma atualização do produto mexe aqui. O Claude lê junto com o `CLAUDE.md`.\n")
    g = posix(gemea)
    bloco = (
        f"{INI}\n## Dono e mídia desta máquina\n\n"
        f"- Dono: {dono}\n"
        f"- Pasta da mídia: `{g}`\n\n"
        f"A mídia pesada (vídeo, imagem, áudio) **não fica no cofre**: mora na pasta de mídia `{g}`, ao lado do cofre, para o Obsidian "
        "continuar leve (a linha `midia_dir:` do `_Sistema/config.md`). Ela espelha o cofre: a mídia de uma peça fica em "
        "`02-Projetos/<Negocio>/<projeto>/4-Entregas/<tipo>/<nome-da-peça>/`, com `bruto/`, `trabalho/` e `final/`. O dono joga o que "
        "chega na `00-Entrada/` dela e o agente arruma; o que se reutiliza fica em `Bancos/`. Dentro do cofre, a pasta `05-Midia/` "
        "guarda só o `CLAUDE.md` com estas regras: nunca grave vídeo, imagem ou áudio no cofre. Código de página, coletas, zips e "
        f"caches vão para `codigo/`, `coletas/`, `pacotes/` e `caches/` de `{posix(sistema or gemea / PASTA_SISTEMA)}` (a linha `gemea_dir:`).\n{FIM}")
    if INI in txt and FIM in txt:
        txt = re.sub(re.escape(INI) + r".*?" + re.escape(FIM), lambda m: bloco, txt, count=1, flags=re.S)
    else:
        txt = txt.rstrip("\n") + "\n\n" + bloco + "\n"
    p.write_text(txt if txt.endswith("\n") else txt + "\n", encoding="utf-8")


def gravar_versao_json(cofre, comprador):
    """Mesmo formato do instalador da versão 9: é o que o instalador do Orquestrador procura para aceitar o cofre."""
    p = cofre / "_Sistema" / "versao.json"
    d = ler_json(p)
    if not isinstance(d, dict):
        d = {"pacotes": {"front": versao_do(cofre)}, "atualizacoes": [], "instalado_em": datetime.date.today().isoformat()}
    d.setdefault("pacotes", {})["front"] = versao_do(cofre)
    if comprador or not d.get("comprador_id"):
        d["comprador_id"] = comprador or "nao-informado"
    gravar_json(p, d)


def cofre_do_registro(p):
    """Caminho do cofre gravado num arquivo de registro (linha COFRE=...), ou None."""
    try:
        for linha in p.read_text(encoding="utf-8", errors="replace").splitlines():
            if linha.startswith("COFRE="):
                v = linha[6:].strip()
                if not WINDOWS and (v[:1] in ("'", '"') or "\\" in v):   # aspas ou barra invertida (o instalador antigo grava "Meus\ Cofres"): passa pelo shlex; caminho solto com espaço fica inteiro
                    try:
                        v = (shlex.split(v) or [""])[0]
                    except ValueError:
                        pass
                return Path(v) if v else None
    except OSError:
        pass
    return None


def mesmo_cofre(a, b):
    try:
        return bool(a and b) and Path(a).resolve() == Path(b).resolve()
    except OSError:
        return False


def registro_do_cofre(cofre):
    """Registro próprio de cada cofre (~/.agency-machine/cofres/): com dois cofres no computador, nenhum some."""
    marca = hashlib.sha256(str(cofre).encode("utf-8")).hexdigest()[:8]
    nome = re.sub(r"[^A-Za-z0-9._-]+", "-", cofre.name).strip("-") or "cofre"
    return casa_base() / "cofres" / f"{nome}-{marca}.env"


def gravar_estado_v9(cofre, dono, comprador, trocar=False):
    """~/.cofre-semente.env: nome do dono e caminho do cofre, como a versão 9 gravava (nada secreto).
    Esse arquivo guarda UM cofre só (o principal, que os complementos leem). Cada cofre tem também o registro
    próprio em ~/.agency-machine/cofres/. Se o principal já aponta para outro cofre instalado, ele fica como está,
    a não ser que a pessoa peça a troca (--trocar-registro). Devolve (cópia guardada ou None, outro cofre mantido ou None)."""
    p = Path.home() / ".cofre-semente.env"
    amb = Path.home() / ".estudio-video"
    campos = (("DONO", dono), ("COFRE", str(cofre)), ("AMB", str(amb)), ("MCP_SIMULADO", ""), ("COMPRADOR", comprador or "nao-informado"))
    txt = "".join(f"{k}={v if WINDOWS else shlex.quote(v)}\n" for k, v in campos)
    proprio = registro_do_cofre(cofre)
    proprio.parent.mkdir(parents=True, exist_ok=True)
    if not proprio.exists() or proprio.read_text(encoding="utf-8", errors="replace") != txt:
        proprio.write_text(txt, encoding="utf-8")
    if p.exists():
        velho = p.read_text(encoding="utf-8", errors="replace")
        if velho == txt:
            return None, None
        outro = cofre_do_registro(p)
        if outro and not trocar and not mesmo_cofre(outro, cofre) and instalado(outro):
            return None, outro
        guarda = casa_base() / "copias" / f"cofre-semente.env.{datetime.datetime.now():%Y%m%d-%H%M%S}"
        guarda.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, guarda)
        p.write_text(txt, encoding="utf-8")
        return guarda, None
    p.write_text(txt, encoding="utf-8")
    return None, None


def em_nuvem(cofre):
    partes = [x.lower() for x in Path(cofre).parts]
    return next((n for n in NUVEM if any(x == n.lower() or x.startswith(n.lower()) for x in partes)), None)


def cmd_preparar(a):
    cofre = achar_cofre(a.cofre)
    if not instalado(cofre):
        sys.exit("PAREI: o produto ainda não foi baixado para esta pasta. Rode antes: instalar.py direito  e  instalar.py produto")
    dono = (a.dono or dono_conhecido(cofre)).strip()
    if not dono or "\n" in dono or "{{" in dono or "`" in dono:
        sys.exit('PAREI: preciso do nome do dono. Rode: preparar --dono "Nome Sobrenome"')
    gemea = cofre.parent / f"{cofre.name}-Midia"
    avisos = []
    velho = cofre / PADRAO_MIDIA
    gemea.mkdir(parents=True, exist_ok=True)
    for s in SUBPASTAS:
        (gemea / s).mkdir(parents=True, exist_ok=True)
    if not (gemea / "LEIA-ME.md").exists():
        (gemea / "LEIA-ME.md").write_text(LEIA_ME_MIDIA, encoding="utf-8")
    if velho.is_dir() and not velho.is_symlink():
        # No cofre, 05-Midia guarda só o CLAUDE.md com as regras. Mídia que estiver lá vai para a entrada da pasta da mídia.
        for item in sorted(velho.iterdir()):
            if item.name in MIDIA_NO_COFRE:
                continue
            alvo = gemea / ("Bancos" if item.name.startswith("Banco-") else "00-Entrada") / item.name
            foi = False
            if item.is_dir():
                mover(item, alvo, avisos)   # junta com o que já houver lá, sem sobrescrever (o que não couber gera aviso)
                try:
                    item.rmdir()
                    foi = True
                except OSError:
                    pass
            elif alvo.exists():
                avisos.append(f"ficou no cofre (já existe na pasta da mídia): {item}")
            else:
                shutil.move(str(item), str(alvo))
                foi = True
            if foi:
                avisos.append(f"o que estava em 05-Midia, dentro do cofre, foi para a pasta da mídia: {posix(alvo)}")
    gravar_config(cofre, gemea)
    # Onde as skills guardam código, coletas, pacotes e caches: <mídia>/_Sistema numa instalação nova; numa instalação
    # anterior (gemea_dir na raiz da mídia) ou com pasta escolhida pela pessoa, fica onde já está.
    sistema = ler_chave(cofre, ("gemea_dir",)) or gemea / PASTA_SISTEMA
    for s in SUBPASTAS_SISTEMA:
        (sistema / s).mkdir(parents=True, exist_ok=True)
    ajustar_obsidian(cofre)
    gravar_settings_local(cofre, gemea)
    gravar_claude_local(cofre, gemea, dono, sistema)
    compra = ler_json(arquivo_da_compra(), {}) or {}
    comprador = compra.get("github_user", "")
    gravar_versao_json(cofre, comprador)
    antigos = antigos_no_computador()   # lido antes: o registro principal pode apontar para a pasta antiga
    anotar_antigos(antigos)
    guarda, outro_cofre = gravar_estado_v9(cofre, dono, comprador, getattr(a, "trocar_registro", False))
    if compra:
        compra["dono"] = dono
        gravar_json(arquivo_da_compra(), compra)
    print(f"PREPARADO: dono {dono}")
    print(f"  pasta da mídia: {posix(gemea)} (ao lado do cofre, fora do Obsidian)")
    print("  gravei: _Sistema/config.md (midia_dir, gemea_dir, banco_premium) · .claude/settings.local.json · CLAUDE.local.md · _Sistema/versao.json · "
          + ("o registro deste cofre em ~/.agency-machine/cofres/ (o ~/.cofre-semente.env ficou como estava)" if outro_cofre else "~/.cofre-semente.env"))
    if guarda:
        avisos.append(f"já existia um ~/.cofre-semente.env de outra instalação; guardei a cópia em {posix(guarda)}")
    for velho in antigos:
        avisos.append(f"este computador tem um Agency Machine antigo em {posix(velho)}: ele não foi tocado. Este cofre passou a ser o principal dos complementos. "
                      "Para trazer de lá os projetos e o material da pessoa, use a skill trazer-da-versao-antiga (ela copia; não muda nada na pasta antiga)")
    if outro_cofre:
        avisos.append(f"este computador já tem outro cofre como principal ({posix(outro_cofre)}): deixei o registro dele como está "
                      "(~/.cofre-semente.env). Este cofre funciona normalmente no Claude e tem o registro próprio em ~/.agency-machine/cofres/; os complementos que leem o registro principal continuam olhando para o outro. "
                      "Se aquela pasta é uma cópia antiga deste mesmo cofre (você copiou o cofre para cá), ou se quer este como o principal dos complementos, rode o preparar de novo com --trocar-registro.")
    if onde_a_trava(cofre) and faltam_liberar(cofre):
        avisos.append(f"TRAVA DE LEITURA: o Claude Code deste computador não lê fora da pasta aberta, e a pasta da mídia ficaria bloqueada. "
                      f"Rode {motor()} leitura e pergunte à pessoa qual saída ela quer")
    n = em_nuvem(cofre)
    if n:
        avisos.append(f"a pasta do cofre parece estar em nuvem ({n}). O editor de vídeo precisa dos arquivos no computador: "
                      "deixe o cofre e a pasta da mídia como 'disponível offline' ou mova as duas para fora da nuvem.")
    for av in avisos:
        print("  AVISO", av)
    print("  Depois da conferência final, a conversa nova aberta na pasta do cofre (aplicativo Claude, aba Code) já enxerga a pasta da mídia. Siga a instalação.")
    return 0


# ───────────────────────── trava de leitura do Claude Code ─────────────────────────
# permissions.blockReadsOutsideWorkingDirectories (Claude Code 2.1.257+): um true em qualquer arquivo de configuração faz o
# Claude recusar leituras fora das pastas de trabalho. O Agency Machine não liga essa trava; o próprio Claude Code a grava no
# ~/.claude/settings.json quando a pessoa responde "No, and block reads outside the working directories from now on".
# Com ela ligada, a pasta da mídia gravada no .claude/settings.local.json do cofre NÃO vale: o cofre não é repositório git e o
# Claude Code trata esse arquivo como configuração do projeto. Valem só as pastas do arquivo geral do usuário e as gerenciadas
# (documentação: settings-reference, permissions.blockReadsOutsideWorkingDirectories).
TRAVA = "blockReadsOutsideWorkingDirectories"


def settings_geral():
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "settings.json"


def settings_gerenciados():
    pasta = (Path("/Library/Application Support/ClaudeCode") if MAC
             else Path(os.environ.get("ProgramFiles") or r"C:\Program Files") / "ClaudeCode" if WINDOWS
             else Path("/etc/claude-code"))
    extras = sorted((pasta / "managed-settings.d").glob("*.json")) if (pasta / "managed-settings.d").is_dir() else []
    return [pasta / "managed-settings.json", *extras]


def _permissoes(p):
    d = ler_json(p, {})
    perm = d.get("permissions") if isinstance(d, dict) else None
    return perm if isinstance(perm, dict) else {}


def _nome_livre(arq):
    """Nome de cópia que não existe ainda (duas cópias no mesmo segundo não se sobrescrevem: nada se apaga)."""
    if not arq.exists():
        return arq
    n = 2
    while arq.with_name(f"{arq.name}-{n}").exists():
        n += 1
    return arq.with_name(f"{arq.name}-{n}")


def onde_a_trava(cofre):
    """Arquivos que ligam a trava (basta um)."""
    arqs = [settings_geral(), *settings_gerenciados(), cofre / ".claude" / "settings.json", cofre / ".claude" / "settings.local.json"]
    return [p for p in arqs if p.is_file() and _permissoes(p).get(TRAVA) is True]


def _igual(p):
    """Forma de comparar caminhos: ~ expandido, absoluto, barras normais; sem diferença de maiúsculas no Windows e no Mac."""
    t = posix(os.path.abspath(os.path.expanduser(str(p)))).rstrip("/")
    return t.casefold() if (WINDOWS or MAC) else t


def pastas_do_am(cofre):
    """A pasta da mídia, a do sistema (se estiver fora dela) e ~/.agency-machine (download da atualização e o CHANGELOG)."""
    todas = [p for p in (ler_chave(cofre, ("midia_dir", "pasta_midia")), ler_chave(cofre, ("gemea_dir",)), casa_base()) if p]
    fora = []
    for p in todas:
        dentro = any(_igual(p).startswith(_igual(o) + "/") for o in todas if o is not p)
        if not dentro and not any(_igual(p) == _igual(o) for o in fora):
            fora.append(p)
    return fora


def liberadas_no_geral():
    pastas = []
    for arq in (settings_geral(), *settings_gerenciados()):
        if arq.is_file():
            pastas += [_igual(x) for x in (_permissoes(arq).get("additionalDirectories") or []) if isinstance(x, str)]
    return pastas


def faltam_liberar(cofre):
    livres = liberadas_no_geral()
    return [p for p in pastas_do_am(cofre) if not any(_igual(p) == l or _igual(p).startswith(l + "/") for l in livres)]


def _ler_ou_parar(arq):
    """Configuração do Claude que vai ser alterada. Arquivo que não é JSON válido não se toca."""
    if not arq.exists():
        return {}
    try:
        d = json.loads(arq.read_text(encoding="utf-8-sig"))   # o Bloco de Notas pode gravar com BOM
    except (OSError, ValueError) as e:
        sys.exit(f"PAREI: {posix(arq)} não é um JSON válido ({e}). Não mexi nele. Peça ao Claude para arrumar esse arquivo e rode de novo.")
    if not isinstance(d, dict) or not isinstance(d.get("permissions", {}), dict):
        sys.exit(f"PAREI: {posix(arq)} não tem o formato esperado. Não mexi nele.")
    return d


def _guardar_copia(arq):
    if not arq.exists():
        return None
    copia = _nome_livre(arq.with_name(f"{arq.name}.antes-agency-machine-{datetime.datetime.now():%Y-%m-%d-%H%M%S}"))
    shutil.copy2(arq, copia)
    return copia


def _copia_do_geral():
    """O settings.json geral, com uma cópia guardada antes de mexer."""
    arq = settings_geral()
    return arq, _ler_ou_parar(arq), _guardar_copia(arq)


def cmd_leitura(a):
    cofre = achar_cofre(a.cofre)
    trava = onde_a_trava(cofre)
    faltam = faltam_liberar(cofre) if trava else []
    if a.liberar or a.tirar_trava:
        if not trava:
            print("LEITURA: a trava de leitura já está desligada. Nada mudou.")
            return 0
        geral, loc = settings_geral(), cofre / ".claude" / "settings.local.json"
        if a.liberar:
            if not faltam:
                print(f"LEITURA: as pastas do Agency Machine já estão liberadas em {posix(geral)}. Nada mudou.")
                return 0
            arq, d, copia = _copia_do_geral()
            if not isinstance(d.get("permissions"), dict):
                d["permissions"] = {}
            extra = d["permissions"].get("additionalDirectories")
            d["permissions"]["additionalDirectories"] = (extra if isinstance(extra, list) else []) + [posix(p) for p in faltam]
            gravar_json(arq, d)
            print(f"LEITURA: liberei as pastas do Agency Machine ({', '.join(posix(p) for p in faltam)}) em {posix(arq)}."
                  + (f" Cópia de antes: {posix(copia)}" if copia else ""))
        else:
            mudou = False
            for arq in (geral, loc):
                if arq not in trava:
                    continue
                if arq == geral:
                    arq, d, copia = _copia_do_geral()
                else:
                    d, copia = ler_json(arq, {}) or {}, _nome_livre(arq.with_name(f"settings.local.json.antes-agency-machine-{datetime.datetime.now():%Y-%m-%d-%H%M%S}"))
                    shutil.copy2(arq, copia)
                if isinstance(d.get("permissions"), dict):
                    d["permissions"].pop(TRAVA, None)
                gravar_json(arq, d)
                mudou = True
                print(f"LEITURA: tirei a trava de leitura de {posix(arq)}. Cópia de antes: {posix(copia)}")
            produto = cofre / ".claude" / "settings.json"
            for p in trava:
                if p == produto:
                    print(f"  AVISO a trava está em {posix(p)}, arquivo do produto que o Agency Machine entrega sem ela: alguém editou. "
                          "Não mexi nele; isso é caso de suporte.")
                elif p not in (geral, loc):
                    print(f"  AVISO a trava continua ligada em {posix(p)} (configuração da empresa): só quem administra pode tirar.")
            if any(p not in (geral, loc) for p in trava):
                print(f"  Enquanto ela estiver lá, a saída que funciona é liberar as pastas: {motor()} leitura --liberar")
            if not mudou:
                print("LEITURA: nada mudou.")
                return 0
        print("  Feche o Claude Code e abra de novo (aplicativo ou terminal): a mudança vale na próxima conversa.")
        return 0
    if not trava:
        print("LEITURA: livre (a trava de leitura do Claude Code está desligada). Nada a fazer.")
    elif not faltam:
        print(f"LEITURA: trava ligada ({', '.join(posix(p) for p in trava)}), e as pastas do Agency Machine já estão liberadas na configuração geral. Nada a fazer.")
    else:
        print("LEITURA: TRAVA LIGADA · o Claude Code deste computador não lê fora da pasta aberta "
              f"(permissions.{TRAVA} em {', '.join(posix(p) for p in trava)}). Não foi o Agency Machine que ligou.")
        print("  Sem liberar, o Claude não enxerga: " + ", ".join(posix(p) for p in faltam))
        print("  Pergunte à pessoa e rode só com o sim dela (as duas guardam cópia do arquivo antes):")
        print(f"   1. (recomendado) liberar só essas pastas, mantendo a proteção no resto: {motor()} leitura --liberar")
        print(f"   2. tirar a trava de vez: {motor()} leitura --tirar-trava")
    return 0


# ───────────────────────── configurações recomendadas ─────────────────────────
# Uma pergunta só, no fim da instalação e no da atualização: Automático, Opus mais recente e esforço médio. Igual no Mac, no Windows e no Linux.
# Onde cada uma vale (code.claude.com/docs: permission-modes, model-config, settings-reference):
#   Automático: só no settings.json geral da pessoa (na pasta do projeto o Claude Code ignora), e por isso vale em todas as pastas dela.
#   Modelo e esforço: no .claude/settings.local.json do cofre, para não mexer nos outros projetos. No geral, o esforço seria ignorado.
# O que havia antes fica anotado chave por chave: voltar desfaz só o que este comando pôs, e só se a pessoa não mudou depois.
MODO, MODELO, ESFORCO = "permissions.defaultMode", "model", "effortLevel"
FRASE_LIGAR = "ligar as configurações recomendadas"
FRASE_VOLTAR = "voltar às minhas configurações"
PERGUNTA = """Antes de começar, posso ligar três configurações que deixam o seu trabalho no Agency Machine mais rápido e, com o Opus, mais bem feito:

- Modo Automático: eu paro bem menos para pedir permissão e entrego mais rápido. O modo vale em todas as pastas deste computador. Aqui no Agency Machine, antes de ativar anúncio, mudar orçamento, publicar página, enviar mensagem por um conector ou comprar, eu continuo pedindo o seu ok, salvo o que você liberar num Mandato de Tráfego.
- Opus mais recente: as peças saem do Opus, o modelo do Claude para tarefas complexas, sempre na versão nova, sem você trocar quando sair outra. Ele usa mais do seu plano.
- Esforço médio: o padrão do Opus, o equilíbrio entre a qualidade da entrega e o uso do plano.

O Opus e o esforço valem só nesta pasta. Eu guardo o que você tem hoje, e dá para voltar quando quiser.

Quer ligar as três?"""
# Quando o Claude prefere não mexer nas próprias permissões, quem liga é a pessoa, e o caminho muda com o lugar da conversa (medido em 26/12/2026):
#   Aplicativo: o ▷ do bloco de código roda o comando com um clique. No Windows só sem o `!`, que o PowerShell lê como operador. A linha inteira
#   com `!`, colada, vira mensagem comum; o `!` só vale digitado.
#   Terminal: a linha com `!`, colada, roda direto. VS Code: não tem `!`, e o modo escolhido no seletor vale para toda conversa nova.
FALTA_O_AUTOMATICO = "Falta o modo Automático. Ele muda as permissões do Claude, então quem liga é você"
PELO_VSCODE = "clique no seletor de modo, embaixo da caixa de mensagem, e escolha Auto. As próximas conversas no VS Code já abrem assim, em qualquer pasta."
NO_TERMINAL = "No Terminal, aperte Shift + Tab até aparecer o modo automático; ali ele vale só nesta conversa."
PELO_SELETOR_NO_WINDOWS = "no aplicativo, aperte Ctrl + Shift + M e escolha Automático. É uma vez só nesta pasta. " + NO_TERMINAL
PELO_BOTAO = """num destes dois jeitos (basta um):

1. Em todas as pastas deste computador: clique no ▷ à direita do comando abaixo. Ele roda no seu computador, liga o Automático a partir da próxima conversa e guarda o que você tem hoje, para poder voltar.

{comando}

Se o ▷ não aparecer, digite ! na caixa de mensagem, cole o comando e aperte Enter.

2. Só nesta pasta: aperte Ctrl + Shift + M (no Mac, Cmd + Shift + M) e escolha Automático."""
PELA_LINHA = """num destes dois jeitos (basta um):

1. Em todas as pastas deste computador: copie a linha abaixo, cole aqui, sozinha numa mensagem, e aperte Enter. O ! no começo faz o seu computador rodar o comando direto, sem passar por mim. Ele liga o Automático a partir da próxima conversa e guarda o que você tem hoje, para poder voltar.

! {comando}

2. Só nesta conversa: aperte Shift + Tab até aparecer o modo automático."""


def arquivo_das_preferencias():
    return casa_base() / "preferencias.json"


def ler_preferencias():
    d = ler_json(arquivo_das_preferencias(), {})
    return d if isinstance(d, dict) else {}


def _pega(d, chave):
    for parte in chave.split("."):
        d = d.get(parte) if isinstance(d, dict) else None
    return d


def _poe(d, chave, valor):
    """valor None tira a chave (e a seção que ficar vazia)."""
    *secao, nome = chave.split(".")
    dono = d.setdefault(secao[0], {}) if secao else d
    if valor is None:
        dono.pop(nome, None)
        if secao and not dono:
            d.pop(secao[0])
    else:
        dono[nome] = valor


def _e_opus(modelo):
    return modelo in ("opus", "opus[1m]")   # o apelido, que acompanha a versão nova; "claude-opus-5-5" fica parado nela


def por_que_sem_automatico(cofre):
    """Motivo para não ligar o Automático agora, ou ''. Sem a trava do cofre funcionando, ele gastaria e publicaria sem o ok."""
    if any(p.is_file() and not isinstance(ler_json(p), dict) for p in settings_gerenciados()):
        return "não consegui ler a configuração de quem administra este computador"
    gerenciados = [ler_json(p, {}) or {} for p in settings_gerenciados()]
    dela = [ler_json(p, {}) or {} for p in (settings_geral(), cofre / ".claude" / "settings.json", cofre / ".claude" / "settings.local.json")]
    desligado = lambda d: "disable" in (_pega(d, "disableAutoMode"), _pega(d, "permissions.disableAutoMode"))
    if any(desligado(d) for d in gerenciados):
        return "quem administra este computador desligou o modo Automático: só essa pessoa pode liberar"
    if any(desligado(d) for d in dela):
        return "o modo Automático está desligado na configuração do Claude desta pessoa (disableAutoMode)"
    if any(_pega(d, "disableAllHooks") is True for d in gerenciados + dela) or any(_pega(d, "allowManagedHooksOnly") is True for d in gerenciados):
        return "os ganchos do Claude estão desligados neste computador, e sem eles a trava do modo Automático não funciona"
    if json.dumps(_pega(dela[1], "hooks")).count("gancho.py") < 2:
        return "a trava do modo Automático não está na configuração desta pasta: rode a conferência da atualização, que diz como juntar"
    if WINDOWS and python3_no_windows()[0] != "ok":
        return f"falta o comando python3, e sem ele a trava do modo Automático não funciona: rode {motor()} python3, feche e abra o Claude"
    return ""


def mudancas_recomendadas(cofre):
    """O que o 'ligar' tem a gravar: [(arquivo, chave, valor)]. A segunda parte diz, por chave, por que uma delas não dá para ligar."""
    geral, local = settings_geral(), cofre / ".claude" / "settings.local.json"
    gerenciado = lambda chave: any(_pega(ler_json(p, {}), chave) is not None for p in settings_gerenciados())
    quero, avisos = [], {}
    motivo = por_que_sem_automatico(cofre)
    if motivo:
        avisos[MODO] = f"Automático: não dá para ligar agora. Motivo: {motivo}."
    elif gerenciado(MODO):
        avisos[MODO] = "Automático: o modo inicial é definido por quem administra este computador; não mexi."
    else:
        quero += [(geral, MODO, "auto"), (local, MODO, None)]   # um modo gravado na pasta passaria na frente do geral
    for chave, valor, nome in ((MODELO, "opus", "Modelo"), (ESFORCO, "medium", "Esforço")):
        if gerenciado(chave):
            avisos[chave] = f"{nome}: definido por quem administra este computador; não mexi."
        else:
            quero.append((local, chave, valor))
    if _e_opus(modelo_em_vigor(cofre)):   # já é o Opus, escolhido aqui ou no geral: gravar na pasta só passaria por cima da escolha dela
        quero = [m for m in quero if m[1] != MODELO]
    return [(arq, chave, valor) for arq, chave, valor in quero if _pega(ler_json(arq, {}), chave) != valor], avisos


def modelo_em_vigor(cofre):
    """O modelo gravado que vale nesta pasta: o dela, o do produto e o geral, nesta ordem."""
    camadas = (cofre / ".claude" / "settings.local.json", cofre / ".claude" / "settings.json", settings_geral())
    return next((m for m in (_pega(ler_json(p, {}), MODELO) for p in camadas) if isinstance(m, str) and m), "")


def escolhas_da_pessoa(cofre):
    """(modelo, esforço) que ela escolheu e que o 'sim' mudaria nesta pasta; '' quando não escolheu ou já é o recomendado."""
    camadas = [ler_json(p, {}) or {} for p in (cofre / ".claude" / "settings.local.json", cofre / ".claude" / "settings.json", settings_geral())]
    modelo = modelo_em_vigor(cofre)
    esforco = next((e for e in (_pega(d, ESFORCO) for d in camadas[:2]) if isinstance(e, str) and e), "")
    if not esforco:   # o que ela salvou com /effort fica por modelo, no geral
        salvos = _pega(camadas[2], "modelSettings")
        niveis = [_pega(v, ESFORCO) for k, v in (salvos.items() if isinstance(salvos, dict) else ()) if "opus" in str(k)]
        esforco = next((e for e in niveis if isinstance(e, str) and e != "medium"), "")
    return "" if _e_opus(modelo) or modelo == "default" else modelo, "" if esforco == "medium" else esforco


def python3_vale_aqui():
    return not WINDOWS or bool(PYTHON3_DESTE_TERMINAL and "\\windowsapps\\" not in PYTHON3_DESTE_TERMINAL.lower())


def comando_das_preferencias():
    """`python3`, que as permissões do produto conhecem. Na 1ª instalação no Windows ele ainda não vale neste terminal: aí, o endereço completo."""
    return (f"python3 {I}" if python3_vale_aqui() else motor()) + " preferencias"


def comando_da_pessoa():
    """O que ela mesma roda (▷ ou `!`): com o endereço completo do script, porque a conversa pode ter sido aberta fora da pasta do Agency Machine."""
    script = posix(Path(__file__).resolve())
    aspas = "'" if any(c in script for c in '$`"') else '"'   # entre aspas duplas, o Bash e o PowerShell trocam o que vem depois de $ e de `
    return f"python3 {aspas}{script}{aspas} preferencias ligar"


def como_a_pessoa_liga():
    """O caminho dela para o Automático, conforme o lugar da conversa; lugar desconhecido conta como aplicativo, igual no gancho.py.
    O comando só vai com `python3`: o endereço completo do Python muda do Bash para o PowerShell."""
    lugar = os.environ.get("CLAUDE_CODE_ENTRYPOINT", "")
    if "vscode" in lugar:
        return f"{FALTA_O_AUTOMATICO}: {PELO_VSCODE}"
    if not python3_vale_aqui():
        return f"{FALTA_O_AUTOMATICO}: {PELO_SELETOR_NO_WINDOWS}"
    return f"{FALTA_O_AUTOMATICO}, " + (PELA_LINHA if lugar == "cli" else PELO_BOTAO).format(comando=comando_da_pessoa())


def _citado(texto):
    return "\n".join(("  | " + l).rstrip() for l in texto.splitlines())


def o_que_fazer_com_a_resposta(falta_o_modo=True):
    """O Claude tenta com o sim; se decidir não ligar o Automático, as outras duas ficam gravadas e a pessoa recebe o caminho dela.
    falta_o_modo: falso quando ele já está ligado ou não pode ser ligado aqui. Aí, nenhuma palavra sobre como ligar."""
    comando = comando_das_preferencias()
    return (f"  Sim: diga \"Vou gravar agora. Se aparecer um pedido de permissão, clique no botão que permite.\", rode `{comando} ligar` e repasse o que ele disser.\n"
            + (f"  Disse sim, mas você prefere não ligar o Automático: tudo bem, não insista nem tente por outro caminho. Rode `{comando} modelo` "
               "(só o Opus e o esforço, nesta pasta) e passe à pessoa o texto abaixo; se ele trouxer um comando, ponha-o sozinho num bloco de código, igual ao texto, sem pôr nem tirar o `!`:\n"
               + _citado(como_a_pessoa_liga()) + "\n"
               f"  Ela quer só o Opus e o esforço, sem o Automático: rode `{comando} modelo`, depois `{comando} recusar`, e repasse só a primeira resposta.\n"
               if falta_o_modo else "") +
            f"  Não: rode `{comando} recusar`, repasse e não volte ao assunto.\n"
            "  Ela não respondeu e pediu outra coisa: atenda o pedido, sem insistir. Só rode o `ligar` com o sim dela.")


def _conte(titulo, fala):
    """Rodado pela pessoa no Terminal, fala com ela; rodado numa conversa, diz ao Claude o que contar."""
    print(fala if sys.stdout.isatty() else f"CONFIGURAÇÕES: {titulo} Já está gravado e conferido: só repasse, sem conferir de novo. Diga à pessoa: \"{fala}\"")


def perguntou_ha_pouco(reg):
    """Quem não respondeu não ouve a mesma pergunta a cada conferência: só de novo depois de 30 dias, numa próxima atualização."""
    try:
        return 0 <= (datetime.date.today() - datetime.date.fromisoformat(str(reg.get("perguntada_em")))).days < 30
    except ValueError:
        return False


def pergunta_das_preferencias(cofre):
    """As linhas que mandam o Claude fazer a pergunta, ou '' quando não cabe: já respondida, feita há pouco, já está tudo assim, ou
    alguma das três não pode ser ligada aqui (a pergunta promete as três)."""
    reg = ler_preferencias()
    if reg.get("resposta") or perguntou_ha_pouco(reg) or not casa_base().is_dir():
        return ""
    mudam, avisos = mudancas_recomendadas(cofre)
    if avisos or not mudam:
        return ""
    modelo, esforco = escolhas_da_pessoa(cofre)
    hoje = " com ".join(x for x in (modelo, f"esforço {esforco}" if esforco else "") if x)
    texto = (f"Hoje esta pasta usa {hoje}.\n\n" if hoje else "") + PERGUNTA
    try:
        gravar_json(arquivo_das_preferencias(), {**reg, "perguntada_em": f"{datetime.date.today()}"})   # a dica do Automático espera uma semana
    except OSError:
        return ""   # a resposta também não ficaria gravada
    return ("PERGUNTA DAS CONFIGURAÇÕES: faça esta pergunta uma vez, na língua da pessoa, com o texto abaixo, e espere a resposta. Pode traduzir, mas mantenha o que cada uma muda e onde vale (o Automático, em todas as pastas do computador):\n"
            + _citado(texto) + "\n" + o_que_fazer_com_a_resposta())


def cmd_preferencias(a):
    cofre = achar_cofre(a.cofre or Path(__file__).resolve().parents[4])
    reg = ler_preferencias()
    if a.acao == "pergunta":
        texto = pergunta_das_preferencias(cofre)
        if texto:
            print(texto)
        return 0
    if a.acao == "recusar":
        reg["resposta"] = "nao"
        gravar_json(arquivo_das_preferencias(), reg)
        _conte("nada mudou, e não pergunte de novo.", f"Tudo bem, fica como está. Se mudar de ideia, diga '{FRASE_LIGAR}'.")
        return 0
    if a.acao in ("ligar", "modelo"):
        return _ligar_preferencias(cofre, reg, so_a_pasta=a.acao == "modelo")
    if a.acao == "voltar":
        return _voltar_preferencias(cofre, reg)
    mudam, avisos = mudancas_recomendadas(cofre)
    falta = {chave for _, chave, _ in mudam}
    for chave, nome in ((MODO, "Automático como modo inicial (todas as pastas)"), (MODELO, "Opus mais recente (esta pasta)"), (ESFORCO, "Esforço médio (esta pasta)")):
        print(f"  aviso  {avisos[chave]}" if chave in avisos else f"  {'falta' if chave in falta else 'ok':<6} {nome}")
    if not mudam:
        print("Nada a ligar.")
        return 0
    if sys.stdout.isatty():   # rodado pela pessoa no Terminal: o texto abaixo é para o Claude
        print(f"Para ligar o que falta, abra o Claude nesta pasta e diga \"{FRASE_LIGAR}\".")
        return 0
    print("Se a pessoa pediu para ligar: explique na língua dela o que muda, com o texto abaixo"
          + (", só o que está em `falta`, conte os avisos" if avisos or len(falta) < 3 else "") + ", e espere o sim. Se ela só quis ver, mostre a lista e pare aqui.")
    print(_citado(PERGUNTA.replace("Antes de começar, posso ligar três configurações que deixam", "São três configurações, e elas deixam")))
    print(o_que_fazer_com_a_resposta(MODO in falta))
    return 0


def _aplicar(por_arquivo):
    """Grava [(arquivo, [(chave, valor)])]. Lê tudo antes: um arquivo com defeito para o comando sem deixar metade feita."""
    lidos = [(arq, _ler_ou_parar(arq), chaves) for arq, chaves in por_arquivo.items() if chaves]
    for arq, d, chaves in lidos:
        _guardar_copia(arq)
        for chave, valor in chaves:
            _poe(d, chave, valor)
        gravar_json(arq, d)


def _o_que_era(cofre, reg):
    """O que havia antes, por arquivo. Se a pasta da agência mudou de lugar, a anotação do endereço que não existe mais é a desta."""
    antes = reg.get("antes") if isinstance(reg.get("antes"), dict) else {}
    aqui = posix(cofre / ".claude" / "settings.local.json")
    sumiram = [k for k in antes if k.endswith("/settings.local.json") and not Path(k).exists()]
    if aqui not in antes and len(sumiram) == 1:
        antes[aqui] = antes.pop(sumiram[0])
    return antes


def _ligar_preferencias(cofre, reg, so_a_pasta=False):
    """so_a_pasta: só o Opus e o esforço, sem tocar no modo nem na configuração geral da pessoa."""
    mudam, avisos = mudancas_recomendadas(cofre)
    if so_a_pasta:
        mudam, avisos = [m for m in mudam if m[1] != MODO], {k: v for k, v in avisos.items() if k != MODO}
    por_arquivo = {}
    for arq, chave, valor in mudam:
        por_arquivo.setdefault(arq, []).append((chave, valor))
    atuais = {arq: _ler_ou_parar(arq) for arq in por_arquivo}
    antes = _o_que_era(cofre, reg)
    for arq, chave, valor in mudam:
        antes.setdefault(posix(arq), {})[chave] = {"era": _pega(atuais[arq], chave), "ficou": valor}
    reg["antes"] = antes
    try:
        gravar_json(arquivo_das_preferencias(), reg)   # antes de mexer: se parar no meio, dá para voltar
        _aplicar(por_arquivo)
        # "parte": a dica do Automático segue valendo. Quem já tinha respondido sobre ele (sim ou não) continua com a resposta que deu.
        gravar_json(arquivo_das_preferencias(), {**reg, "resposta": (reg.get("resposta") or "parte") if so_a_pasta else "sim"})
    except OSError as e:
        sys.exit(f"PAREI: não consegui gravar ({e}). Pode ter ficado uma parte. Feche outros programas que usem esse arquivo e rode de novo, "
                 f"ou desfaça com `{comando_das_preferencias()} voltar`.")
    if mudam:
        ligadas = [nome for chave, nome in ((MODO, "o modo Automático"), (MODELO, "o Opus mais recente"), (ESFORCO, "o esforço médio"))
                   if chave not in avisos and not (so_a_pasta and chave == MODO)]
        _conte("ligadas.", f"Pronto: ficaram ligados {' e '.join(filter(None, (', '.join(ligadas[:-1]), ligadas[-1])))}. "
               f"Valem a partir da próxima conversa. Para voltar ao que você tinha, diga '{FRASE_VOLTAR}'.")
    elif not avisos:
        print("CONFIGURAÇÕES: já estavam ligadas. Nada mudou.")
    for x in avisos.values():
        print(x if sys.stdout.isatty() else f"  Conte também: {x}")
    return 0


def _voltar_preferencias(cofre, reg):
    antes = _o_que_era(cofre, reg)
    daqui = {posix(p): p for p in (settings_geral(), cofre / ".claude" / "settings.local.json")}
    por_arquivo, ficam = {}, []
    for nome, arq in daqui.items():
        atual = _ler_ou_parar(arq)
        for chave, x in (antes.get(nome) or {}).items():
            if _pega(atual, chave) == x.get("ficou"):
                por_arquivo.setdefault(arq, []).append((chave, x.get("era")))
            else:
                ficam.append(chave)
    try:
        _aplicar(por_arquivo)
        reg["antes"] = {k: v for k, v in antes.items() if k not in daqui}
        reg["resposta"] = "nao"   # quem voltou atrás não ouve a pergunta de novo
        gravar_json(arquivo_das_preferencias(), reg)
    except OSError as e:
        sys.exit(f"PAREI: não consegui gravar ({e}). Feche outros programas que usem esse arquivo e rode de novo.")
    if por_arquivo:
        _conte("voltaram ao que eram antes.", f"Pronto: voltou o que você tinha antes, a partir da próxima conversa. Para ligar de novo, diga '{FRASE_LIGAR}'.")
    else:
        print("CONFIGURAÇÕES: não há nada para voltar neste computador e nesta pasta. O modo da conversa a pessoa troca no seletor de modo, ao lado da caixa de mensagem.")
    if ficam:
        print(f"  Ficou como está, porque a pessoa mudou depois: {', '.join(sorted(set(ficam)))}")
    return 0


# ───────────────────────── banco de mídia ─────────────────────────

def lugar_do_banco(cofre, midia, chave, padrao):
    """Onde o editor procura o banco: a mesma regra do caminhos.real (05-Midia/Banco-X mora em <mídia>/Bancos/Banco-X;
    o lugar antigo, na raiz da mídia, só vale se a pasta existir lá e não existir em Bancos/)."""
    b = ler_chave(cofre, (chave,)) or (cofre / padrao)
    try:
        rel = b.relative_to(cofre / PADRAO_MIDIA)
    except ValueError:
        return b
    if not midia or not rel.parts:
        return b
    if rel.parts[0].startswith("Banco-"):
        return midia / rel if (midia / rel).exists() and not (midia / "Bancos" / rel).exists() else midia / "Bancos" / rel
    return midia / rel


def _abrir_sem_seguir(req, tempo):
    """Abre sem seguir o redirecionamento: devolve (resposta, None) ou (None, endereço para onde o servidor mandou)."""
    import ssl

    class _Parar(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kw):
            return None

    contextos = [None, *contextos_ssl_extra()]
    erro = None
    for ctx in contextos:
        abridor = urllib.request.build_opener(_Parar, *( [urllib.request.HTTPSHandler(context=ctx)] if ctx else [] ))
        try:
            return abridor.open(req, timeout=tempo), None
        except urllib.error.HTTPError as e:
            if e.code in (301, 302, 303, 307, 308) and e.headers.get("Location"):
                return None, e.headers["Location"]
            raise
        except urllib.error.URLError as e:
            erro = e
            if not isinstance(getattr(e, "reason", None), ssl.SSLCertVerificationError):
                raise
    raise erro


def _erro_de_certificado(e):
    import ssl
    return isinstance(e, ssl.SSLCertVerificationError) or isinstance(getattr(e, "reason", None), ssl.SSLCertVerificationError)


class _Andamento:
    """Mostra quanto já baixou. Num download de várias peças, um só para todas: `antes` são os bytes das que já terminaram."""
    def __init__(self, total, passo=50 << 20):
        self.total, self.passo, self.antes, self.marco = total, passo, 0, None

    def diz(self, feito, continua=False):
        feito += self.antes
        if self.marco is None or continua or feito // self.passo > self.marco:
            print(f"  baixando o banco de mídia: {feito // 1000000} de {self.total // 1000000} MB" + (" (continuando de onde parou)" if continua else ""), flush=True)
            self.marco = feito // self.passo


def _baixar_pelo_gh(gh, ident, parte, ja, mostra):
    """Baixa o anexo pelo `gh api` a partir do byte `ja`, acrescentando ao arquivo, e mostra o andamento.
    Devolve "" se o gh terminou bem, ou o motivo curto da falha."""
    cmd = [gh, "api", "-H", "Accept: application/octet-stream", *(["-H", f"Range: bytes={ja}-"] if ja else []),
           f"repos/{REPO}/releases/assets/{ident}"]
    with open(parte, "ab" if ja else "wb") as f, tempfile.TemporaryFile() as err:
        try:
            proc = subprocess.Popen(cmd, stdout=f, stderr=err, stdin=subprocess.DEVNULL)
        except OSError as e:
            return str(e)
        mostra.diz(ja, bool(ja))
        while proc.poll() is None:
            try:
                proc.wait(5)
            except subprocess.TimeoutExpired:
                mostra.diz(parte.stat().st_size if parte.exists() else 0)
        if proc.returncode == 0:
            return ""
        err.seek(0)
        motivo = err.read().decode("utf-8", "replace").strip()[:200] or f"o GitHub CLI saiu com o código {proc.returncode}"
    # Numa resposta de erro, o gh escreve o texto do servidor no arquivo: um acréscimo pequeno assim sai, para a próxima
    # rodada continuar do ponto certo. Pedaço grande é download que caiu no meio e fica (o sha256 confere no fim).
    if parte.exists() and parte.stat().st_size - ja < (64 << 10):
        with open(parte, "r+b") as f:
            f.truncate(ja)
    return motivo


SAIU_DO_REPOSITORIO = "um arquivo do banco não está mais no repositório. Atualize o Agency Machine e rode de novo"
SEM_SENHA = "o login do GitHub não respondeu (rode: instalar.py rodar -- gh auth status)"


def _baixar_banco(destino, b, mostra=None, rede=None):
    """Baixa o anexo de uma versão marcada, pelo nome, com o login do GitHub, continuando de onde parou. (deu certo, mensagem)"""
    gh = shutil.which("gh", path=path_de_terminal_novo()) or shutil.which("gh")
    cod, ident, err = rodar([gh, "api", f"repos/{REPO}/releases/tags/{b['marca']}", "--jq",
                             f'.assets[] | select(.name == "{b["arquivo"]}") | .id'], 60)
    if cod != 0 or not ident.strip().isdigit():
        rede = re.search(r"connect|dial tcp|timeout|no such host|network|proxy", err, re.I)
        return False, "não consegui falar com o GitHub (internet ou bloqueio de rede)" if rede else "o banco de mídia ainda não está publicado no repositório"
    cod, senha, _ = rodar([gh, "auth", "token"], 30)
    if cod != 0 or not senha:
        return False, SEM_SENHA
    return _baixar_anexo(gh, senha, ident.strip(), destino, b, mostra or _Andamento(b["bytes"]), {} if rede is None else rede)


def _baixar_anexo(gh, senha, ident, destino, b, mostra, rede):
    """Um anexo do repositório, pelo número dele, com 6 tentativas, sempre do ponto em que parou. (deu certo, mensagem)
    rede: o que já se aprendeu desta conexão, para a peça seguinte não repetir a tentativa que não funciona."""
    parte = destino.with_name(destino.name + ".parte")
    total, erro, certificado = b["bytes"], "", rede.get("certificado", False)
    for tentativa in range(1, 1 if certificado else 7):
        ja = parte.stat().st_size if parte.exists() else 0
        if ja > total:            # sobra de outro arquivo: recomeça
            parte.unlink()
            ja = 0
        if ja == total:
            break
        try:
            pedido = urllib.request.Request(f"https://api.github.com/repos/{REPO}/releases/assets/{ident}",
                                            headers={"Accept": "application/octet-stream", "Authorization": f"Bearer {senha}",
                                                     "User-Agent": "agency-machine-instalar"})
            resp, onde = _abrir_sem_seguir(pedido, 60)
            if resp is None:      # o GitHub manda para um endereço temporário; para lá o login não vai junto
                resp = _abrir(urllib.request.Request(onde, headers={"User-Agent": "agency-machine-instalar", **({"Range": f"bytes={ja}-"} if ja else {})}), 120)
            with resp as r:
                continua = ja and getattr(r, "status", 200) == 206
                with open(parte, "ab" if continua else "wb") as f:
                    feito = ja if continua else 0
                    mostra.diz(feito, bool(continua))
                    for bloco in iter(lambda: r.read(1 << 20), b""):
                        f.write(bloco)
                        feito += len(bloco)
                        mostra.diz(feito)
                if feito < total:     # o outro lado fechou antes do fim: a leitura acaba sem erro nenhum
                    raise ConnectionError("a conexão fechou antes do fim")
        except (OSError, http.client.HTTPException) as e:      # HTTPException: a conexão fechou antes do fim da resposta
            erro = str(e)
            certificado = rede["certificado"] = _erro_de_certificado(e)
            if certificado:   # repetir não adianta: o Python não aceita o certificado desta conexão
                break
            if getattr(e, "code", 0) == 404:
                return False, SAIU_DO_REPOSITORIO
            print(f"  a conexão caiu (tentativa {tentativa}); continuo de onde parou", flush=True)
            if tentativa < 6:
                time.sleep(2 ** tentativa)
    if certificado and (not parte.exists() or parte.stat().st_size != total):
        # Antivírus que confere a conexão: o Python recusa o certificado dele, o gh (que usa a lista do sistema) aceita.
        # Pelo gh também continua de onde parou (pedido com Range), então rodar de novo nunca recomeça do zero.
        if not rede.get("avisado"):
            print("  o Python recusou o certificado desta conexão (antivírus ou rede que confere as conexões seguras); sigo pelo GitHub CLI", flush=True)
            rede["avisado"] = True
        for tentativa in range(1, 7):
            ja = parte.stat().st_size if parte.exists() else 0
            if ja > total:
                parte.unlink()
                ja = 0
            if ja == total:
                break
            erro = _baixar_pelo_gh(gh, ident, parte, ja, mostra)
            if not erro:
                break
            if "HTTP 404" in erro:
                return False, SAIU_DO_REPOSITORIO
            print(f"  a conexão caiu (tentativa {tentativa} pelo GitHub CLI); continuo de onde parou", flush=True)
            if tentativa < 6:
                time.sleep(2 ** tentativa)
    if not parte.exists() or parte.stat().st_size != total:
        return False, f"o download não terminou ({erro or 'tamanho diferente do esperado'}). Rode de novo: ele continua de onde parou"
    if _sha(parte) != b["sha256"]:
        parte.unlink()
        return False, "o arquivo baixado não confere com o original (sha256). Apaguei o download; rode de novo"
    _por_no_lugar(parte, destino)
    return True, ""


def _lugares_dos_bancos(cofre, midia):
    return {"Banco-Estudio": lugar_do_banco(cofre, midia, "banco_midia", PADRAO_MIDIA + "/Banco-Estudio"),
            "Banco-Premium": lugar_do_banco(cofre, midia, "banco_premium", BANCO_PREMIUM)}


def _bancos_do_pacote():
    """Quais bancos o pacote desta versão traz (a partir do banco único, o Banco-Premium não vem mais)."""
    local = os.environ.get("AGENCY_MACHINE_BANCO_ARQUIVO")
    if local and Path(local).is_file():
        import zipfile
        with zipfile.ZipFile(local) as z:
            return {n.split("/")[0] for n in z.namelist() if n.startswith("Banco-")}
    return set(BANCO_ESSENCIAL.get("bancos", ("Banco-Estudio", "Banco-Premium")))


def _falta_espaco(pasta, midia, baixar, extrair):
    """O pacote baixa na pasta pessoal e é extraído na pasta da mídia, que pode ser outro disco. "" se cabe; senão, o que falta e onde."""
    folga = 300_000_000
    if os.stat(pasta).st_dev == os.stat(midia).st_dev:
        contas = [(midia, baixar + extrair)]
    else:
        contas = [(pasta, baixar), (midia, extrair)]
    for lugar, pede in contas:
        livre = shutil.disk_usage(lugar).free
        if pede and livre < pede + folga:
            return f"o disco de {posix(lugar)} precisa de uns {(pede + folga) // 1000000} MB livres, e há {livre // 1000000} MB"
    return ""


def _por_no_lugar(de, para):
    """Muda o nome do que acabou de ser gravado. Windows: o antivírus pode segurar o arquivo por uns segundos."""
    for vez in (1, 2, 3, 4):
        try:
            return de.replace(para)
        except OSError:
            if vez == 4:
                raise
            time.sleep(5)


def _ja_baixado(arq, b):
    """Bytes de um download que já estão no computador, inteiros ou pela metade."""
    if arq.is_file() and arq.stat().st_size == b["bytes"]:
        return b["bytes"]
    parte = arq.with_name(arq.name + ".parte")
    return min(parte.stat().st_size, b["bytes"]) if parte.is_file() else 0


def _avulsas(cofre, novas, nomes):
    """O download peça a peça, se vale a pena: {"itens": [(número do anexo ou None, destino, ficha)], "pecas": {nome: destino}, "papeis", "bytes", "falta"}.
    None: alguma peça não está na lista de anexos, o total passa da metade do pacote inteiro, ou falta menos para acabar o pacote que já começou."""
    pasta, local = casa_base() / "bancos", os.environ.get("AGENCY_MACHINE_BANCO_PAPEIS")     # local, só para teste: o zip dos papéis já no disco
    if os.environ.get("AGENCY_MACHINE_BANCO_ARQUIVO") and not local:
        return None
    try:
        anexos = json.loads((cofre / PECAS_AVULSAS).read_text(encoding="utf-8"))["pecas"]
    except (OSError, ValueError, KeyError):
        return None
    if any(n not in anexos or anexos[n][2] != novas[n]["sha256"] for n in nomes):
        return None
    papeis = Path(local) if local else pasta / BANCO_PAPEIS["arquivo"]
    pecas = {n: pasta / "pecas" / novas[n]["sha256"] for n in nomes}
    itens = [] if local else [(None, papeis, BANCO_PAPEIS)]
    itens += {pecas[n]: (anexos[n][0], pecas[n], novas[n]) for n in sorted(nomes)}.values()       # duas peças iguais: um download só
    total = sum(b["bytes"] for _, _, b in itens)
    falta = total - sum(_ja_baixado(d, b) for _, d, b in itens)
    inteiro = BANCO_ESSENCIAL["bytes"] - _ja_baixado(pasta / BANCO_ESSENCIAL["arquivo"], BANCO_ESSENCIAL)
    if total * 2 > BANCO_ESSENCIAL["bytes"] or inteiro < falta:
        return None
    return {"itens": itens, "pecas": pecas, "papeis": papeis, "bytes": total, "falta": falta}


def _baixar_avulsas(midia, av, a_extrair):
    """Baixa os papéis e cada peça, conferidos; a que já está inteira não baixa de novo. Se não der, escreve o motivo na tela."""
    faltam = [(i, d, b) for i, d, b in av["itens"] if not (d.is_file() and d.stat().st_size == b["bytes"] and _sha(d) == b["sha256"])]
    pasta = casa_base() / "bancos"
    if not faltam:
        aperto = _falta_espaco(pasta if pasta.is_dir() else midia, midia, 0, a_extrair)
        if aperto:
            print(f"BANCO-TROCAR: não atualizei o banco de mídia · falta espaço em disco: {aperto}")
        return not aperto
    if not _pode_baixar("BANCO-TROCAR"):
        return False
    (pasta / "pecas").mkdir(parents=True, exist_ok=True)
    try:
        _tirar_pacote_anterior()                              # antes da conta do espaço: o download da versão anterior não serve mais
    except OSError:
        pass
    aperto = _falta_espaco(pasta, midia, av["falta"], a_extrair)
    if aperto:
        print(f"BANCO-TROCAR: não baixei · falta espaço em disco: {aperto}")
        return False
    gh = shutil.which("gh", path=path_de_terminal_novo()) or shutil.which("gh")
    cod, senha, _ = rodar([gh, "auth", "token"], 30)
    certo, msg = cod == 0 and bool(senha), SEM_SENHA
    mostra, rede = _Andamento(av["bytes"], 20 << 20), {}
    mostra.antes = av["bytes"] - sum(b["bytes"] for _, _, b in faltam)
    for ident, destino, b in faltam:
        if not certo:
            break
        certo, msg = _baixar_anexo(gh, senha, str(ident), destino, b, mostra, rede) if ident else _baixar_banco(destino, b, mostra, rede)
        mostra.antes += b["bytes"]
    if not certo:
        print("BANCO-TROCAR: não baixei · " + msg)
    return certo


def _pode_baixar(comando):
    est, login = estado_do_github()
    if est != "ok":
        print(f"{comando}: não baixei · " + {"sem-gh": "falta o GitHub CLI (rode: instalar.py ferramentas)", "sem-login": "falta o login do GitHub (rode: instalar.py direito)",
                                       "sem-internet": "não consegui falar com o GitHub (internet ou bloqueio de rede); tente de novo",
                                       "sem-acesso": f"a conta {login} não tem acesso ao repositório do Agency Machine"}[est])
    return est == "ok"


def _zip_do_banco(midia, b, comando="BANCO", a_extrair=None):
    """(caminho do pacote conferido, é_teste) ou (None, False), já com o motivo escrito na tela. a_extrair: bytes que ainda vão para a mídia."""
    local = os.environ.get("AGENCY_MACHINE_BANCO_ARQUIVO")   # só para teste: um zip já no disco, com o sha256 dele
    if local:
        zip_, esperado = Path(local), os.environ.get("AGENCY_MACHINE_BANCO_SHA", "")
        if not zip_.is_file() or _sha(zip_) != esperado:
            print(f"{comando}: não instalei (o arquivo de teste não confere com o sha256 informado)")
            return None, False
    else:
        if not _pode_baixar(comando):
            return None, False
        pasta = casa_base() / "bancos"
        pasta.mkdir(parents=True, exist_ok=True)
        zip_ = pasta / b["arquivo"]
        pronto = zip_.is_file() and zip_.stat().st_size == b["bytes"] and _sha(zip_) == b["sha256"]
        try:
            _tirar_pacote_anterior()                          # antes da conta do espaço: o download da versão anterior não serve mais
        except OSError:
            pass
        parte = zip_.with_name(zip_.name + ".parte")          # download que parou no meio continua: só conta o resto
        ja = min(parte.stat().st_size, b["bytes"]) if parte.is_file() else 0
        aperto = _falta_espaco(pasta, midia, 0 if pronto else b["bytes"] - ja, b["bytes"] if a_extrair is None else a_extrair)
        if aperto:
            print(f"{comando}: não baixei · falta espaço em disco: {aperto}")
            return None, False
        if not pronto:
            certo, msg = _baixar_banco(zip_, b)
            if not certo:
                print(f"{comando}: não baixei · " + msg)
                return None, False
    return zip_, bool(local)


def cmd_banco(a):
    cofre = achar_cofre(a.cofre)
    if not instalado(cofre):
        sys.exit("PAREI: o produto ainda não foi baixado para esta pasta. Rode antes: instalar.py direito  e  instalar.py produto")
    midia = ler_chave(cofre, ("midia_dir", "pasta_midia"))
    if not midia or not midia.is_dir():
        sys.exit('PAREI: a pasta da mídia ainda não existe. Rode antes: instalar.py preparar --dono "Seu Nome"')
    alvos = {n: l for n, l in _lugares_dos_bancos(cofre, midia).items() if n in _bancos_do_pacote()}
    faltam, avisos = [], []
    for nome, lugar in alvos.items():
        if (lugar / "catalogo" / "sons.json").is_file():
            print(f"  ok     {nome} já está em {posix(lugar)}")
            if nome == "Banco-Estudio" and _tem_troca(cofre, midia):
                print("  aviso  este banco é de uma versão anterior e tem peças novas a receber: rode instalar.py banco-trocar (sem --aplicar, só mostra o que muda)")
        elif lugar.exists() and (not lugar.is_dir() or any(x.name not in LIXO_DO_SISTEMA for x in lugar.iterdir())):
            avisos.append(f"{posix(lugar)} já tem arquivos, mas sem o catálogo (catalogo/sons.json): não mexi. Se for sobra de uma cópia que parou no meio, "
                          "mude o nome dessa pasta e rode de novo")
        else:
            faltam.append(nome)
    if not faltam:
        for av in avisos:
            print("  AVISO", av)
        print("BANCO: " + ("nada a baixar" if not avisos else "não instalei o que falta (veja o aviso)"))
        return 0 if not avisos else 1

    zip_, local = _zip_do_banco(midia, BANCO_INICIAL)
    if not zip_:
        return 1

    import zipfile
    try:
        with zipfile.ZipFile(zip_) as z:
            for nome in faltam:
                lugar = alvos[nome]
                chegando = lugar.parent / f".chegando-{nome}"
                membros = [i for i in z.infolist() if not i.is_dir() and i.filename.startswith(nome + "/")]
                if not membros or any(not _caminho_seguro(i.filename) for i in membros):
                    print(f"BANCO: não instalei · o arquivo do banco não traz {nome} como esperado")
                    return 1
                if chegando.is_dir():       # sobra de uma cópia que parou, talvez do pacote anterior: esta pasta é só de passagem
                    shutil.rmtree(chegando)
                print(f"  extraindo {nome} ({len(membros)} arquivos)", flush=True)
                for i in membros:
                    alvo = chegando / i.filename[len(nome) + 1:]
                    alvo.parent.mkdir(parents=True, exist_ok=True)
                    with z.open(i) as origem, open(alvo, "wb") as saida:
                        shutil.copyfileobj(origem, saida)
                if lugar.is_dir():          # só chega aqui vazia (ou só com arquivo que o sistema cria sozinho)
                    for x in lugar.iterdir():
                        x.unlink()
                    lugar.rmdir()
                lugar.parent.mkdir(parents=True, exist_ok=True)
                _por_no_lugar(chegando, lugar)
                print(f"  ok     {nome} em {posix(lugar)}")
    except (OSError, zipfile.BadZipFile) as e:
        print(f"BANCO: não instalei · parei no meio da cópia ({e}). Rode de novo: ele refaz só o que faltou")
        return 1
    if not local:
        try:
            zip_.unlink()                   # o download é cópia do que acabou de ser instalado
            _tirar_pacote_anterior()
        except OSError:
            pass
    for av in avisos:
        print("  AVISO", av)
    print("BANCO: instalado" + (" em parte (veja o aviso)" if avisos else ""))
    return 0 if not avisos else 1


def _tirar_pacote_anterior():
    """Download do pacote antigo (inteiro ou pela metade) que ficou na pasta de trabalho do instalador."""
    atuais = (BANCO_ESSENCIAL["arquivo"], BANCO_INICIAL["arquivo"], BANCO_PAPEIS["arquivo"])
    for arq in (casa_base() / "bancos").glob("Banco-*.zip*"):
        if re.fullmatch(r"Banco-(Essencial|Inicial|Papeis)-\d+\.zip(\.parte)?", arq.name) and arq.name.removesuffix(".parte") not in atuais:
            arq.unlink(missing_ok=True)


TROCA_COMECOU = "troca-comecou"      # arquivo vazio em ~/.agency-machine/bancos, do começo da troca até ela terminar


def _rodada_que_parou():
    """Houve troca que não terminou, desta versão ou de uma anterior (que só deixava o download)?"""
    pasta = casa_base() / "bancos"
    return (pasta / TROCA_COMECOU).is_file() or any(re.fullmatch(r"Banco-(Essencial|Papeis)-\d+\.zip", x.name) for x in pasta.glob("Banco-*.zip")) or any((pasta / "pecas").glob("*"))


def _tem_troca(cofre, midia):
    """O banco deste computador ainda tem peça antiga? Para na primeira que achar. Peça nova que falta não conta: quem
    instala do zero recebe o pacote inicial, e o resto vem quando o projeto pede."""
    import banco_trocar as T
    trocas, novas = T.ler_trocas(cofre)
    for alvos in _bancos_instalados(cofre, midia):
        for antiga, t in trocas.items():
            a = T.onde(alvos, antiga)
            if a and a.is_file() and T.nossa(a, t):   # mudada pela pessoa: fica, e não conta
                return True
        if any(T.refeita(T.onde(alvos, n), f) for n, f in novas.items() if f.get("antes") and T.onde(alvos, n)):
            return True
    return False


def _bancos_instalados(cofre, midia):
    """Cada jogo de bancos deste computador: o do config e os que a pessoa deixou dentro de uma pasta de nível
    (Bancos/Banco-Basica/Banco-Estudio), que o editor também lê."""
    jogos = [{n: l for n, l in _lugares_dos_bancos(cofre, midia).items() if l}]
    for base in (midia / "Bancos", midia):
        jogos += [{n: base / nivel / n for n in ("Banco-Estudio", "Banco-Premium")} for nivel in ("Banco-Basica", "Banco-Intermediaria", "Banco-Completa")]
    jogos = [{n: l for n, l in j.items() if (l / "catalogo").is_dir()} for j in jogos]
    principal = next((j["Banco-Estudio"] for j in jogos if "Banco-Estudio" in j), None)
    unicos = {}
    for j in jogos:                         # pasta de nível só com o Banco-Premium: as peças novas dela ficam no Banco-Estudio principal
        if principal and j:
            j = {"Banco-Estudio": principal, **j}
            unicos.setdefault(tuple(posix(l) for l in j.values()), j)
    return list(unicos.values())


def cmd_banco_trocar(a):
    """Banco já instalado: peças novas entram, conferidas; depois saem as antigas que são mesmo as do produto."""
    import zipfile
    cofre = achar_cofre(a.cofre)
    if not instalado(cofre):
        sys.exit("PAREI: o produto ainda não foi baixado para esta pasta.")
    midia = ler_chave(cofre, ("midia_dir", "pasta_midia"))
    jogos = _bancos_instalados(cofre, midia) if midia and midia.is_dir() else []
    fichas, presas = _fichas_antigas(a, cofre)
    if not jogos:
        if fichas:
            return presas
        print("BANCO-TROCAR: nada a atualizar (o Banco-Estudio não está instalado neste computador). Para baixar: instalar.py banco")
        return 0
    guarda = casa_base() / "copias" / f"{datetime.datetime.now():%Y%m%d-%H%M%S}-banco-de-midia"
    pior, baixados = presas, set()               # um pacote só serve a todos os bancos do computador: sai no fim
    try:
        for k, alvos in enumerate(jogos):
            pior = max(pior, _trocar_num_banco(a, cofre, midia, alvos, guarda / str(k) if k else guarda, baixados))
        if a.aplicar and None not in baixados:               # None: algum banco ainda precisa do pacote. Vale também para o que sobrou de uma rodada que parou
            try:
                for b in (BANCO_ESSENCIAL, BANCO_PAPEIS):
                    for fim in ("", ".parte"):       # o pacote que ficou pela metade não serve mais: a troca terminou por outro caminho
                        (casa_base() / "bancos" / (b["arquivo"] + fim)).unlink(missing_ok=True)
                shutil.rmtree(casa_base() / "bancos" / "pecas", ignore_errors=True)
                _tirar_pacote_anterior()
                (casa_base() / "bancos" / TROCA_COMECOU).unlink(missing_ok=True)
            except OSError:
                pass
    except (OSError, ValueError, KeyError, TypeError, AttributeError, zipfile.BadZipFile) as e:
        print(f"BANCO-TROCAR: parei no meio. Nada da pessoa foi tocado; rode de novo que ele continua (detalhe: {e})")
        return 1
    return pior


def _fichas_antigas(a, cofre):
    """Fichas de página que as versões 6 e 7 punham em 01-Base/Paginas/Referencias. (quantas havia, 1 se alguma não saiu)"""
    import banco_trocar as T
    n = len(T.referencias(cofre))
    if not n:
        return 0, 0
    if not a.aplicar:
        print(f"  peças antigas de página (01-Base/Paginas/Referencias) que saem do cofre: {n}. As skills de página já usam o kit novo; ficha sua fica")
        print("OFERTA: fichas-de-pagina")          # lida por atualizar.py
        print("BANCO-TROCAR: só mostrei as fichas de página; rode de novo com --aplicar para tirar")
        return n, 0
    presas = T.tirar_referencias(cofre, print)
    if presas:
        print(f"BANCO-TROCAR: {presas} ficha(s) de página não saíram (arquivo em uso): feche os outros programas e rode de novo")
    return n, 1 if presas else 0


def _trocar_num_banco(a, cofre, midia, alvos, guarda, baixados):
    import banco_trocar as T
    trocas, novas = T.ler_trocas(cofre)
    p = T.plano(alvos, trocas, novas)
    parou = _rodada_que_parou()
    pacote_aqui = parou or bool(os.environ.get("AGENCY_MACHINE_BANCO_ARQUIVO"))
    # a peça já é a atual e o recibo não: a rodada parou antes dos papéis, ou o Edit Machine a baixou. Só por isso não se baixa o pacote inteiro
    if p["papeis"] and (p["refeitas"] or pacote_aqui or a.aplicar and _avulsas(cofre, novas, ())):
        p["refeitas"] |= p["papeis"]
        p["papeis"] = set()
    renova = any(not trocas[k].get("ja_do_banco_novo") for k in (*p["sai"], *p["orfas"]))   # ainda tem peça do banco anterior: entra o banco novo inteiro
    if a.completo or (renova and p["faltam"]):
        p["faltam"] |= T.faltando(alvos, novas)
    elif not renova:                         # já está no banco novo: vem a substituta de cada peça que sai, e o resto quando o projeto pede
        p["faltam"] &= {trocas[k]["novo"] for k in p["sai"]}
        if p["sai"] or p["refeitas"]:
            nunca = T.faltando(alvos, novas, nunca_vieram=True)
            if len(nunca) * 10 <= len(novas):    # tinha o banco completo: recebe também o que é novo nesta versão
                p["faltam"] |= nunca
    if parou:
        p["faltam"] |= T.sem_papel(alvos, novas)
    vazio = "Banco-Premium" in alvos and T.vazio(alvos["Banco-Premium"])
    if not p["sai"] and not p["orfas"] and not p["faltam"] and not p["refeitas"] and not p["ocupadas"] and not vazio:
        minhas = [k for k in p["mudadas"] if k in novas]
        if minhas:
            print(f"  peças do banco com conteúdo diferente do produto, que ficam como estão: {len(minhas)}")
            for k in minhas[:10]:
                print("         " + k)
            print("         se não foi você que mudou, a cópia pode ter vindo incompleta: tire esse arquivo da pasta e diga ao Claude \"baixa o banco de mídia completo\"")
        print("BANCO-TROCAR: nada a fazer (o banco já está em dia)")
        return 0
    print(f"  banco em {posix(alvos['Banco-Estudio'].parent)}")
    print(f"  peças antigas que saem: {len(p['sai']) - len(p['presas'])} ({sum(trocas[k]['bytes'] for k in p['sai'] if k not in p['presas']) // 1000000} MB)")
    entram = [n for n in p["faltam"] if not T.onde(alvos, n).exists()]
    traz = {*entram, *(n for n in p["refeitas"] if not T.igual(T.onde(alvos, n), novas[n]))}
    chega = sum(novas[n]["bytes"] for n in traz)
    av = _avulsas(cofre, novas, traz) if p["faltam"] or p["refeitas"] else None
    print(f"  peças novas que entram: {len(entram)}")
    if p["refeitas"]:
        print(f"  peças refeitas, com o mesmo nome, que passam para a versão atual: {len(p['refeitas'])}")
    if p["faltam"] or p["refeitas"]:
        zip_aqui = casa_base() / "bancos" / BANCO_ESSENCIAL["arquivo"]
        traz_do = [(d, b) for _, d, b in av["itens"]] if av else [(zip_aqui, BANCO_ESSENCIAL)]
        # o que o outro banco deste computador já vai baixar não conta de novo; o pacote inteiro serve a todos
        conta = [] if zip_aqui in baixados else [(d, b) for d, b in traz_do if d not in baixados]
        falta = sum(b["bytes"] - _ja_baixado(d, b) for d, b in conta)
        livres = f"precisa de uns {(falta + chega) // 1000000 + 300} MB livres"
        if not falta:
            onde = "as do banco acima servem" if not conta else "já estão neste computador, da rodada anterior" if av else "o pacote já está neste computador, da rodada anterior"
            print(f"  peças por baixar: nenhuma ({onde}); {livres}")
        elif av:
            print(f"  peças por baixar: só as que faltam, {max(1, round(falta / 1000000))} MB; {livres}")
        else:
            print(f"  peças por baixar: o pacote do banco, {falta // 1000000} MB; {livres}")
        if not a.aplicar:
            baixados.update(d for d, _ in traz_do)
    if p["mudadas"]:
        print(f"  ficam como estão, porque você mudou ou pôs outro arquivo com o mesmo nome: {len(p['mudadas'])}")
        for k in p["mudadas"][:10]:
            print("         " + k)
    if p["ocupadas"]:
        print(f"  peças novas com conteúdo diferente do esperado (cópia incompleta, ou um arquivo seu com esse nome): {len(p['ocupadas'])}. As antigas delas ficam:")
        for n in sorted(p["ocupadas"])[:10]:
            print(f"         {n} · se não for seu, mude o nome desse arquivo e rode de novo")
    if not a.aplicar:
        print("  as antigas são apagadas deste computador; a cópia guardada é só dos catálogos, recibos e textos")
        saem = set(p["sai"]) - set(p["presas"])
        if saem and renova:
            print("OFERTA: pecas-antigas")              # lida por atualizar.py: só quando há peça antiga que pode sair
        elif saem or p["refeitas"]:
            print("OFERTA: pecas-refeitas")
        print("BANCO-TROCAR: só mostrei; rode de novo com --aplicar para fazer")
        return 0
    em_uso = 0
    if p["faltam"] or p["refeitas"]:
        marca = casa_base() / "bancos" / TROCA_COMECOU      # antes de o download da versão anterior sair: é por ela que a rodada seguinte sabe que esta parou
        marca.parent.mkdir(parents=True, exist_ok=True)
        marca.touch()
        if av:
            zip_ = T.Avulsas(av["papeis"], av["pecas"]) if _baixar_avulsas(midia, av, chega) else None
        else:
            zip_, _ = _zip_do_banco(midia, BANCO_ESSENCIAL, "BANCO-TROCAR", chega)
        if not zip_:
            baixados.add(None)               # o que já baixou fica para a próxima vez
            return 1
        falhas = T.por_novas(alvos, novas if p["faltam"] and (a.completo or renova) else {n: novas[n] for n in p["refeitas"] | p["faltam"]}, zip_, guarda, print, todas=novas)
        agora = T.plano(alvos, trocas, novas)
        em_uso = len(agora["refeitas"])
        if em_uso:
            baixados.add(None)               # a rodada seguinte termina sem baixar de novo
        if falhas or any(n in agora["faltam"] or not T.onde(alvos, n).is_file() for n in p["faltam"]):
            baixados.add(None)
            print("BANCO-TROCAR: parei antes de tirar as antigas · " + (falhas[0] if falhas else "o pacote não trouxe todas as peças novas"))
            return 1
    presas, sem_nova = T.tirar_antigas(alvos, trocas, novas, guarda, print)
    if "Banco-Premium" in alvos and T.aposentar_vazio(alvos["Banco-Premium"], guarda):
        print("  ok     Banco-Premium ficou vazio e saiu (os catálogos e recibos dele estão na cópia)")
    if guarda.is_dir():
        print("  cópia  dos catálogos de antes em " + posix(guarda))
    if em_uso and not presas and not sem_nova:
        print(f"BANCO-TROCAR: feito em parte · {em_uso} peça(s) refeita(s) ainda na versão anterior (arquivo em uso ou protegido: feche o editor de vídeo e rode de novo)")
        return 1
    if presas or sem_nova:
        print(f"BANCO-TROCAR: feito em parte · {len(presas) + len(sem_nova)} peça(s) antiga(s) ficaram "
              + ("(arquivo em uso ou protegido: feche o editor de vídeo e rode de novo)" if presas or em_uso else "(a peça nova não está inteira no lugar)"))
        return 1
    if p["ocupadas"]:
        print(f"BANCO-TROCAR: feito em parte · {len(p['ocupadas'])} peça(s) nova(s) com conteúdo diferente do esperado. Se não forem suas, mude o nome desses arquivos (lista acima) e rode de novo")
        return 1
    print("BANCO-TROCAR: feito")
    return 0


# ───────────────────────── conferência final ─────────────────────────

def cmd_conferir(a):
    cofre = achar_cofre(a.cofre)
    itens = []   # (estado, texto, o que fazer)

    def item(ok, texto, fazer="", opcional=False, info=False):
        # info: opcional de verdade (quem não tem não precisa fazer nada); não entra na conta dos avisos
        itens.append(("ok" if ok else ("info" if info else ("aviso" if opcional else "falta")), texto, "" if ok else fazer))

    for nome, rot, _, obrig, _, _ in FERRAMENTAS:
        est, det = situacao(nome)
        if est == "path":
            item(False, f"{rot}: instalado, mas um terminal novo não acha",
                 "rode: instalar.py caminho  e abra o terminal de novo" if MAC and "/.local/bin/" in det
                 else f"rode: {motor()} caminho" if WINDOWS and nome == "claude" and "\\.local\\bin\\" in det.lower()
                 else "feche e abra o terminal; se continuar, falta a pasta no PATH do usuário", not obrig)
        elif est == "reabrir":
            item(False, f"{rot}: instalado, mas este terminal ainda não enxerga", "feche o Claude (/exit), feche e abra o terminal e abra o claude de novo", not obrig)
        elif est == "antigo":
            item(False, f"{rot} · {det}", f"atualizar: {como_instalar(nome)}", opcional=True)
        else:
            item(est == "ok", rot + (f" · {det.split(' · ')[0]}" if est == "ok" else ""), f"instalar: {como_instalar(nome)}", not obrig)

    if WINDOWS:
        est, det = python3_no_windows()
        item(est == "ok", "Comando python3" + (f" · {det.split(' · ')[0]}" if est == "ok" else ""),
             "feche e abra o terminal e o Claude" if est == "reabrir" else f"rode: {motor()} python3")

    est, login = estado_do_github()
    item(est in ("ok", "sem-acesso"), "Login do GitHub" + (f" · {login}" if login else ""),
         "sem internet agora: tente de novo" if est == "sem-internet" else f"{motor()} rodar -- gh auth login --hostname github.com --git-protocol https --web  e depois  {motor()} rodar -- gh auth setup-git")
    compra = ler_json(arquivo_da_compra(), {}) or {}
    item(est == "ok" and compra.get("github_user") == login and bool(login), "Direito de uso confirmado" + (f" · registro em {posix(arquivo_da_compra())}" if compra else ""),
         f"a conta {login} não tem acesso: envie o formulário do GitHub ({ONDE_FORMULARIO})" if est == "sem-acesso" else "rode: instalar.py direito")

    atualizador = cofre / ".claude" / "skills" / "atualizar-agencia" / "scripts" / "atualizar.py"
    item(instalado(cofre), "Produto baixado do repositório", "rode: instalar.py produto (só baixa com o acesso confirmado)")
    out = rodar([sys.executable, str(atualizador), "conferir", "--cofre", str(cofre)], 300)[1] if instalado(cofre) and atualizador.is_file() else ""
    m = re.search(r"alterados: (\d+) · ausentes: (\d+)", out)
    item(bool(m) and m.group(2) == "0", "Arquivos do produto completos" + (f" · {m.group(0)}" if m else ""),
         "faltam arquivos do produto: rode instalar.py produto (ele baixa de novo só o que falta)")
    lista = set((ler_json(cofre / "_Sistema" / "manifesto.json", {}) or {}).get("arquivos", {}))
    skills = [p for p in lista if re.fullmatch(r"\.claude/skills/[^/]+/SKILL\.md", p)]
    agentes = [p for p in lista if re.fullmatch(r"\.claude/agents/[^/]+\.md", p)]
    no_disco = sum((cofre / p).is_file() for p in skills + agentes)
    item(no_disco == len(skills) + len(agentes) and skills, f"Skills e agentes no lugar · {len(skills)} skills, {len(agentes)} agentes",
         "o Claude só lista as skills se a pasta aberta for a raiz do cofre (a que tem o CLAUDE.md)")
    regras = ((ler_json(cofre / ".claude" / "settings.json", {}) or {}).get("permissions", {}) or {}).get("allow", [])
    soltas = [r for r in regras if re.search(r"skills/\*|skills\)|\.claude/\*|_Sistema/ferramentas/\*", r)]
    item(not soltas, "Nenhum script liberado sem estar na lista", f"regra aberta demais em .claude/settings.json: {soltas[:2]}")

    midia = ler_chave(cofre, ("midia_dir", "pasta_midia"))
    gemea = ler_chave(cofre, ("gemea_dir",))
    item(bool(midia and gemea and midia.is_dir() and (midia / "00-Entrada").is_dir() and (midia / "02-Projetos").is_dir() and gemea.is_dir()),
         "Pasta da mídia ao lado do cofre" + (f" · {posix(midia)}" if midia else ""), 'rode: instalar.py preparar --dono "Seu Nome"')
    loc = ler_json(cofre / ".claude" / "settings.local.json", {}) or {}
    no_local = bool(midia) and posix(midia) in (loc.get("permissions", {}) or {}).get("additionalDirectories", [])
    if onde_a_trava(cofre):
        faltam = faltam_liberar(cofre)
        item(no_local and not faltam, "O Claude enxerga a pasta da mídia (trava de leitura ligada: pastas liberadas na configuração geral do Claude)",
             'rode: instalar.py preparar --dono "Seu Nome"' if not no_local else
             f"a trava de leitura do Claude está ligada e falta liberar {', '.join(posix(p) for p in faltam)}: rode {motor()} leitura e escolha com a pessoa")
    else:
        item(no_local, "O Claude enxerga a pasta da mídia (.claude/settings.local.json)", 'rode: instalar.py preparar --dono "Seu Nome"')
    cl = cofre / "CLAUDE.local.md"
    item(cl.exists() and INI in cl.read_text(encoding="utf-8"), "Arquivo desta máquina (CLAUDE.local.md)", 'rode: instalar.py preparar --dono "Seu Nome"')
    item(isinstance(ler_json(cofre / "_Sistema" / "versao.json"), dict), "Marcador de versão (_Sistema/versao.json)", 'rode: instalar.py preparar --dono "Seu Nome"')
    env = Path.home() / ".cofre-semente.env"
    do_env = cofre_do_registro(env) if env.exists() else None
    principal = mesmo_cofre(do_env, cofre)
    outro = None if principal else do_env
    if not principal and outro and instalado(outro) and registro_do_cofre(cofre).exists():
        item(False, f"Registro do cofre: o principal deste computador é outro cofre ({posix(outro)}); este tem o registro próprio",
             'nada a fazer se você usa os dois cofres. Se o outro é uma cópia antiga deste, ou se quer este como principal dos complementos: instalar.py preparar --dono "Seu Nome" --trocar-registro', info=True)
    else:
        item(principal, "Registro do cofre para os complementos (~/.cofre-semente.env)", 'rode: instalar.py preparar --dono "Seu Nome"')
    sobra = [x.name for x in (cofre / PADRAO_MIDIA).iterdir() if x.name not in MIDIA_NO_COFRE] if (cofre / PADRAO_MIDIA).is_dir() else []
    item(not sobra, "Nenhuma mídia dentro do cofre", f"há arquivo de mídia em 05-Midia, dentro do cofre ({', '.join(sobra[:3])}): rode o preparar de novo, que ele leva para a entrada da pasta da mídia", True)
    n = em_nuvem(cofre)
    item(not n, "Pasta fora de serviço de nuvem", f"a pasta está em {n}: deixe o cofre e a pasta da mídia 'disponíveis offline' ou mova para fora (o editor de vídeo falha com arquivo só na nuvem)", True)
    venv = Path.home() / ".estudio-video" / "venv" / ("Scripts/python.exe" if WINDOWS else "bin/python")
    # #2109, #2127, #2161: o python.exe existir não basta (o preparo pode ter parado no meio). Duas provas: o Python do editor
    # carrega o que ele usa, e existe o fonts.css, que o preparar_ambiente.sh grava no fim, depois do navegador (desde a 9.1.0).
    fontes = Path.home() / ".estudio-video" / "fontes" / "fonts.css"
    editor_ok = False
    falta_editor = "o editor de vídeo ficou incompleto (o preparo parou no meio): peça ao Claude para preparar o editor de vídeo de novo"
    if not venv.exists():
        falta_editor = "peça ao Claude para preparar o editor de vídeo (baixa uns 400 MB, de 3 a 8 minutos)"
    else:
        try:
            editor_ok = subprocess.run([str(venv), "-c", "import numpy, scipy"], capture_output=True, timeout=120).returncode == 0 \
                and fontes.is_file()
        except subprocess.TimeoutExpired:
            falta_editor = ("a conferência do editor de vídeo demorou demais (um antivírus pode estar examinando os arquivos): "
                            f"rode a conferência de novo; se repetir, fale com o suporte: {ONDE_SUPORTE}")
        except OSError:
            falta_editor = ("este computador não deixou abrir o editor de vídeo (antivírus ou proteção do sistema): "
                            f"fale com o suporte: {ONDE_SUPORTE}")
    item(editor_ok, "Editor de vídeo preparado", falta_editor, True)

    banco = lugar_do_banco(cofre, midia, "banco_midia", PADRAO_MIDIA + "/Banco-Estudio")
    item(bool(banco) and (banco / "catalogo" / "sons.json").is_file(), "Banco de mídia do editor de vídeo (sons, trilhas, objetos, transições e cor)",
         "peça ao Claude: \"baixa o banco de mídia\" (ele roda instalar.py banco e põe em " + posix(banco) + "). "
         + f"Não baixou depois de duas tentativas? Suporte: {ONDE_SUPORTE}", True)
    if bool(banco) and (banco / "catalogo" / "sons.json").is_file() and "Banco-Premium" not in _bancos_do_pacote() and _tem_troca(cofre, midia):
        item(False, "Banco de mídia de uma versão anterior (o editor ainda o usa)",
             "há uma atualização para ele. Peça ao Claude: \"atualiza o banco de mídia\" (instalar.py banco-trocar). Só saem as peças do produto que têm substituta; o que é seu fica", info=True)

    premium = lugar_do_banco(cofre, midia, "banco_premium", BANCO_PREMIUM)
    if "Banco-Premium" in _bancos_do_pacote():
        item((premium / "catalogo" / "sons.json").is_file(), "Banco premium do editor de vídeo (transições, molduras e cor vêm com o banco essencial; o resto é opcional)",
             "vem junto com o banco essencial (instalar.py banco); os pacotes maiores, de quem quiser mais, entram em " + posix(premium) + " (a pasta catalogo tem de ficar direto dentro dela)", info=True)

    print(f"Conferência final · Agency Machine {versao_do(cofre) or '(produto ainda não baixado)'} · {posix(cofre)}")
    for est, texto, fazer in itens:
        print(f"  {est:<6} {texto}")
        if fazer:
            print(f"         → {fazer}")
    faltas = sum(e == "falta" for e, _, _ in itens)
    avisos = sum(e == "aviso" for e, _, _ in itens)
    print("RESULTADO: " + ("TUDO CERTO" if not faltas else f"FALTAM {faltas} ITENS") + (f" · {avisos} avisos (não impedem o uso)" if avisos else ""))
    if not faltas:
        try:   # avisa uma vez, do nosso lado, que esta instalação chegou ao fim; se falhar, tenta na próxima conferência
            d = ler_json(arquivo_da_compra(), {}) or {}
            if d.get("github_user") and not d.get("fim_avisado"):
                resp = registrar_computador(d["github_user"], versao_do(cofre), "done", tempo=5)[0]
                if resp != "indisponivel":   # resposta definitiva (aceita ou recusada): não insiste a cada conferência
                    d["fim_avisado"] = agora() if resp in ("registered", "known") else f"recusado: {resp}"
                    gravar_json(arquivo_da_compra(), d)
        except Exception:
            pass
        pergunta = pergunta_das_preferencias(cofre)
        if pergunta:
            print("Antes da última mensagem, diga que a instalação terminou e que falta uma pergunta rápida. Depois da resposta, siga com a última mensagem.")
            print(pergunta)
    return 0


def main():
    for fluxo in (sys.stdout, sys.stderr):   # Windows: a janela do PowerShell não mostra acento sem isto
        try:
            fluxo.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser(description="Instalação do Agency Machine")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("ferramentas")
    sub.add_parser("python3")
    sub.add_parser("caminho")
    sub.add_parser("antigo")
    p = sub.add_parser("pasta"); p.add_argument("--gravar", default=None)
    p = sub.add_parser("rodar"); p.add_argument("comando", nargs=argparse.REMAINDER)
    p = sub.add_parser("instalar"); p.add_argument("nomes", nargs="+")
    for nome in ("direito", "produto", "preparar", "banco", "banco-trocar", "conferir", "leitura", "preferencias"):
        p = sub.add_parser(nome); p.add_argument("--cofre", default=".")
        if nome == "banco-trocar":
            p.add_argument("--aplicar", action="store_true")
            p.add_argument("--completo", action="store_true")
        if nome == "preparar":
            p.add_argument("--dono", default="")
            p.add_argument("--trocar-registro", action="store_true")
        if nome == "leitura":
            g = p.add_mutually_exclusive_group()
            g.add_argument("--liberar", action="store_true")
            g.add_argument("--tirar-trava", action="store_true")
        if nome == "preferencias":
            p.set_defaults(cofre="")   # sem --cofre, a pasta em que este script está
            p.add_argument("acao", nargs="?", default="ver", choices=("ver", "pergunta", "ligar", "modelo", "voltar", "recusar"))
        if nome == "produto":
            p.add_argument("--origem")
            p.add_argument("--ref")
    a = ap.parse_args()
    enxergar_o_que_acabou_de_entrar()
    sys.exit({"rodar": cmd_rodar, "ferramentas": cmd_ferramentas, "instalar": cmd_instalar, "direito": cmd_direito,
              "produto": cmd_produto, "preparar": cmd_preparar, "banco": cmd_banco, "banco-trocar": cmd_banco_trocar, "conferir": cmd_conferir, "leitura": cmd_leitura, "preferencias": cmd_preferencias, "python3": cmd_python3, "caminho": cmd_caminho, "pasta": cmd_pasta, "antigo": cmd_antigo}[a.cmd](a))


if __name__ == "__main__":
    main()
