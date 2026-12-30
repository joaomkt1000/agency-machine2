#!/usr/bin/env python3
"""Atualizador do Agency Machine (formato novo, a partir da 9.1).

Baixa a versão nova para FORA do cofre, confere cada arquivo contra a lista
com sha256 da versão (_Sistema/manifesto.json), guarda cópia do que vai trocar
e só então aplica. Nunca apaga nada e nunca toca nos arquivos do dono.

    atualizar.py conferir --cofre <pasta>
    atualizar.py baixar   --cofre <pasta> [--origem <endereço ou pasta>] [--ref <versão>]
    atualizar.py plano    --cofre <pasta>
    atualizar.py mostrar  --cofre <pasta> --arquivo <arquivo>
    atualizar.py aplicar  --cofre <pasta> [--trocar <arquivo>]... [--manter <arquivo>]...
    atualizar.py desfazer --cofre <pasta>
    atualizar.py aviso    --cofre <pasta> [--agora]   confere o acesso e se há versão nova, no máximo uma vez por semana
    atualizar.py aviso    --cofre <pasta> --pular <versão>   a pessoa não quer esta versão: só volta a oferecer na próxima
    atualizar.py marcar   --cofre <pasta>             põe a conta do GitHub do comprador na linha de licença das skills e dos agentes

Só biblioteca padrão do Python. Roda igual no macOS e no Windows.
"""
import argparse
import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import unicodedata
from datetime import datetime
from pathlib import Path, PurePosixPath

ORIGEM_PADRAO = os.environ.get("AGENCY_MACHINE_ORIGEM") or "https://github.com/agency-machine/cofre.git"   # a variável é só para teste
REPO = os.environ.get("AGENCY_MACHINE_REPO") or "agency-machine/cofre"
DIAS_ENTRE_CONFERENCIAS = 7
ONDE_RENOVAR = "agencymachine.com.br"
ONDE_SUPORTE = "support.agencymachine.com.br/suporte"
MANIFESTO = "_Sistema/manifesto.json"
CLAUDE_MINIMO = (2, 1, 345)   # abaixo desta, o Claude Code perde o modo Automático em 16/02/2027 (aplicativo: 19.9903.1)
# Produtos à parte que moram no cofre e têm repositório próprio: nome, marca que a instalação deles grava, repositório
# e o que a pessoa diz para atualizar. A conferência semanal avisa quando há versão nova de um que esteja instalado.
# O terceiro item é um arquivo do próprio produto: marca sem ele é resto de um produto que a pessoa tirou do cofre.
MODULOS = (
    ("Orquestrador", "06-Dados/Orquestrador/instalacao.json", "_Sistema/Fabrica/Orquestrador/fila.py",
     "agency-machine/orquestrador", "atualiza o Orquestrador"),
    ("Content Machine", "06-Dados/Content-Machine/instalacao.json", "_Sistema/Content-Machine/CLAUDE.md",
     "agency-machine/content-machine", "atualiza o Content Machine"),
)

# Arquivos e pastas do dono. O atualizador recusa qualquer lista que os cite,
# mesmo que a lista venha do repositório.
DO_DONO = (
    "_Sistema/config.md",
    "_Sistema/Erros-Corrigidos.md",
    "_Sistema/versao.json",
    "_Sistema/skills-produto.json",
    "CLAUDE.local.md",
    ".claude/settings.local.json",
    ".cofre-semente",
    ".obsidian/",
    "01-Base/Cardapio/",
    ".git/",
    "_backup/",
    "00-Entrada/",
    "02-Projetos/",
    "03-Validados/",
    "04-Mercado/",
    "05-Midia/",
    "06-Dados/",
)


class Parar(Exception):
    """Erro que se explica ao dono e encerra sem mexer em nada."""


def casa_base():
    return Path(os.environ.get("AGENCY_MACHINE_HOME") or Path.home() / ".agency-machine")


def sha256(caminho):
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def do_dono(rel):
    baixo = PurePosixPath(rel).as_posix().lower()   # ./x e x//y contam como x e x/y
    for p in DO_DONO:
        p = p.lower()
        if baixo == p or (p.endswith("/") and baixo.startswith(p)):
            return True
    return False


def ler_manifesto(caminho, de_onde):
    if not caminho.is_file():
        raise Parar(f"Não achei a lista de arquivos ({MANIFESTO}) {de_onde}.")
    try:
        m = json.loads(caminho.read_text(encoding="utf-8"))
        versao, arquivos = m["versao"], m["arquivos"]
        assert isinstance(versao, str) and isinstance(arquivos, dict)
    except Exception:
        raise Parar(f"A lista de arquivos {de_onde} está ilegível.")
    limpos = {}
    for rel, soma in arquivos.items():
        rel = unicodedata.normalize("NFC", rel)
        p = PurePosixPath(rel)
        if (p.is_absolute() or ".." in p.parts or "\\" in rel or ":" in rel
                or not rel or p.as_posix() != rel   # só caminho já normalizado: sem "./", "//" nem "/" no fim
                or rel == MANIFESTO or do_dono(rel)
                or not isinstance(soma, str) or len(soma) != 64):
            raise Parar(f"A lista de arquivos {de_onde} cita um caminho que não é de produto: {rel}")
        limpos[rel] = soma
    return versao, limpos


def no_cofre(cofre, rel):
    return cofre.joinpath(*rel.split("/"))


# ------------------------------------------------------- marca do comprador
# As skills e os agentes instalados levam, logo abaixo da linha de licença, a conta do GitHub de quem
# comprou. A linha é só do cofre: o repositório não a tem. Para a conferência, o plano e o desfazer
# continuarem valendo, a soma de um arquivo do cofre é sempre tirada SEM essa linha.

MARCA = "> Licenciado para a conta do GitHub: "
_LEVA_MARCA = re.compile(r"\.claude/(?:skills/[^/]+/SKILL\.md|agents/[^/]+\.md)")
_LINHA_MARCA = re.compile(rb"^> Licenciado para a conta do GitHub: [A-Za-z0-9_-]{1,39}\r?\n", re.M)
_LINHA_LICENCA = re.compile("^> \\*\\*Licença de uso pessoal e intransferível\\*\\*[^\n]*\n".encode("utf-8"), re.M)
_LOGIN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9_-]{0,38})")   # o _ existe nas contas de empresa


def leva_marca(rel):
    return bool(_LEVA_MARCA.fullmatch(rel))


def sem_marca(dados):
    return _LINHA_MARCA.sub(b"", dados, count=1)


def soma_no_cofre(alvo, rel):
    """sha256 de um arquivo do cofre, sem contar a linha da marca do comprador. Arquivo que o computador não
    deixa ler (antivírus) devolve "": não bate com nenhuma lista, e o plano o trata como editado pelo dono."""
    try:
        if not leva_marca(rel):
            return sha256(alvo)
        return hashlib.sha256(sem_marca(alvo.read_bytes())).hexdigest()
    except OSError:
        return ""


def marcar_arquivo(alvo, login):
    """Põe (ou troca) a linha da marca. Devolve True se o arquivo ficou marcado."""
    atual = alvo.read_bytes()
    limpo = sem_marca(atual)
    m = _LINHA_LICENCA.search(limpo)
    if not m:
        return False
    novo = limpo[:m.end()] + (MARCA + login).encode("utf-8") + b"\n" + limpo[m.end():]
    if novo != atual:
        tmp = alvo.with_name(alvo.name + ".novo-am")
        tmp.write_bytes(novo)
        os.replace(tmp, alvo)
    return True


def marcar(cofre, rels):
    """Marca os arquivos pedidos com a conta do registro de instalação. Sem registro válido, não marca nada."""
    login = ler_compra().get("github_user", "") if registro_de_instalacao() else ""
    if not _LOGIN.fullmatch(login or ""):
        return None, 0
    n = 0
    for rel in rels:
        alvo = no_cofre(cofre, rel)
        try:
            if leva_marca(rel) and alvo.is_file() and marcar_arquivo(alvo, login):
                n += 1
        except OSError:   # arquivo aberto ou só de leitura: a marca fica para a próxima vez, nada quebra
            pass
    return login, n


def abrir_cofre(texto):
    cofre = Path(texto).expanduser().resolve()
    if not (cofre / "CLAUDE.md").is_file() or not (cofre / "_Sistema").is_dir():
        raise Parar(f"A pasta {cofre} não parece ser o cofre do Agency Machine.")
    return cofre


# Antivírus que confere as conexões seguras (Avast, Kaspersky, ESET…) põe o certificado dele só na lista do Windows.
# A mesma regra está em instalar.py, atualizar.py, base.py (suporte), orquestrador.py e content_machine.py: mudou uma, mude as cinco.
# O Git do Windows usa a lista própria (OpenSSL) e falha com estas mensagens; o navegador e o gh passam.
ERRO_CERTIFICADO = re.compile(r"SSL certificate problem|unable to get local issuer certificate|certificate verify failed|"
                              r"self[- ]signed certificate|OpenSSL verify result", re.I)
ERRO_REVOGACAO = re.compile(r"CRYPT_E_NO_REVOCATION_CHECK|CRYPT_E_REVOCATION_OFFLINE|revocation", re.I)


def tentativas_git_windows(codigo, erro):
    """Depois de um Git que falhou por certificado no Windows: a lista de certificados do Windows (a do navegador) e,
    só se o erro for da conferência de revogação, a mesma lista sem essa conferência. Fora disso, nada a tentar."""
    if os.name != "nt" or codigo == 0:
        return []
    sem_revogacao = ["-c", "http.sslBackend=schannel", "-c", "http.schannelCheckRevoke=false"]
    if ERRO_CERTIFICADO.search(erro or ""):
        return [["-c", "http.sslBackend=schannel"], sem_revogacao]
    if ERRO_REVOGACAO.search(erro or ""):   # o Git já usa a lista do Windows e o antivírus barra só a conferência de revogação
        return [sem_revogacao]
    return []


def git(*args, cwd=None):
    def uma(extra):
        try:
            return subprocess.run(
                ["git", "-c", "core.autocrlf=false", "-c", "core.longpaths=true", *extra, *args],
                cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace",
            )
        except FileNotFoundError:
            raise Parar("O Git não está instalado neste computador.")

    r = uma([])
    for extra in tentativas_git_windows(r.returncode, r.stderr):
        r = uma(extra)
        if r.returncode == 0 or not ERRO_REVOGACAO.search(r.stderr or ""):
            break
    return r


# ------------------------------------------------------- acesso (direito de uso)
# A rotina única de conferência depois da instalação. Regras: no máximo uma vez por semana, ao buscar
# atualização ou pelo `aviso`; sem acesso, a atualização para;
# a rotina nunca apaga nem trava nada, e o texto à pessoa não promete nada sobre o que já está instalado; o `aviso` sai sempre com código 0.

def arquivo_da_compra():
    return casa_base() / "license.json"


def ler_compra():
    try:
        d = json.loads(arquivo_da_compra().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def registro_de_instalacao():
    """O registro só vale quando foi gravado pela instalação, com o acesso confirmado.
    Um arquivo deixado pela versão 9, ou criado por outro caminho, não conta."""
    d = ler_compra()
    return d.get("instalado_por") == "instalar-agencia" and bool(d.get("github_user"))


def carimbar(_so_anotar=False, **campos):
    """Grava o resultado da conferência no arquivo da compra, sem perder o que já está lá.
    Nunca cria o arquivo: quem cria é a instalação, com o acesso confirmado."""
    if not arquivo_da_compra().is_file():
        return
    d = ler_compra()
    d.update(campos)
    if not _so_anotar:   # anotar um campo não conta como conferência: a data dela não anda
        d["conferido_em"] = datetime.now().astimezone().isoformat(timespec="seconds")
    try:
        p = arquivo_da_compra()
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".novo-am")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        os.replace(tmp, p)
    except OSError:
        pass


def dias_desde_a_conferencia():
    try:
        quando = datetime.fromisoformat(ler_compra().get("conferido_em", ""))
        return (datetime.now().astimezone() - quando.astimezone()).days
    except (TypeError, ValueError):
        return None


def _gh(*args, tempo=40):
    gh = shutil.which("gh")
    if not gh:
        return 127, "", ""
    try:
        r = subprocess.run([gh, *args], capture_output=True, text=True, timeout=tempo, encoding="utf-8", errors="replace")
        return r.returncode, (r.stdout or "").strip(), (r.stderr or "").strip()
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, "", f"timeout {e}"


_REDE = re.compile(r"connect|dial tcp|timeout|no such host|network|proxy", re.I)


def estado_do_acesso():
    """('ok'|'sem-acesso'|'sem-login'|'sem-internet'|'sem-gh', login)"""
    cod, login, err = _gh("api", "user", "--jq", ".login")
    if cod == 127:
        return "sem-gh", ""
    if cod != 0 or not login:
        return ("sem-internet" if _REDE.search(err) else "sem-login"), ""
    cod, _, err = _gh("api", f"repos/{REPO}", "--jq", ".full_name")
    if cod == 0:
        return "ok", login
    return ("sem-internet" if _REDE.search(err) else "sem-acesso"), login


def versao_publicada(tempo=40):
    cod, out, _ = _gh("api", f"repos/{REPO}/contents/VERSION", "--jq", ".content", tempo=tempo)
    if cod != 0 or not out:
        return ""
    try:
        return base64.b64decode(out).decode("utf-8").strip().lstrip("v")
    except ValueError:
        return ""


_VERSAO = re.compile(r"(\d+(?:\.\d+)*)(?:[-.]?(dev|rc)[-.]?(\d*))?")


def ordem_da_versao(v):
    """'2.0.0-rc8' → ((2, 0, 0), (1, 8)): serve para dizer qual de duas versões é a mais nova.
    Versão de ensaio (dev) vem antes da candidata (rc), que vem antes da final. Formato que não reconhece: None."""
    m = _VERSAO.fullmatch((v or "").strip().lower().lstrip("v"))
    if not m:
        return None
    fase = {"dev": 0, "rc": 1, None: 2}[m.group(2)]
    nums = [int(x) for x in m.group(1).split(".")]
    while len(nums) > 1 and nums[-1] == 0:   # 2.1 e 2.1.0 são a mesma versão
        nums.pop()
    return tuple(nums), (fase, int(m.group(3) or 0))


def mais_nova(publicada, instalada):
    """Só é novidade quando a publicada vem depois da instalada (um cofre de ensaio pode estar à frente)."""
    a, b = ordem_da_versao(instalada), ordem_da_versao(publicada)
    return bool(a and b and b > a)


# ---------------------------------------------------------- oferta da versão nova
# O gancho (gancho.py) e o `aviso` dividem o mesmo arquivo de estado, para a pergunta sair no máximo uma vez por dia.

def arquivo_dos_avisos():
    return casa_base() / "avisos.json"


def ler_avisos():
    try:
        d = json.loads(arquivo_dos_avisos().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def gravar_avisos(d):
    if not casa_base().is_dir():
        return
    p = arquivo_dos_avisos()
    tmp = p.with_name(f"{p.name}.{os.getpid()}.novo-am")   # duas conversas abertas ao mesmo tempo não disputam o rascunho
    try:
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        os.replace(tmp, p)
    except OSError:
        tmp.unlink(missing_ok=True)


def notas_da_versao(changelog, versao):
    """O que o CHANGELOG diz da versão: {'principal': ..., 'experimente': ...}. Nota no formato antigo devolve vazio."""
    m = re.search(rf"^## v?{re.escape(versao)}(?![\d.]).*?$(.*?)(?=^## |\Z)", changelog, re.M | re.S)
    achado = {}
    for chave, rotulo in (("principal", "O principal"), ("experimente", "Experimente")):
        n = re.search(rf"^\*\*{rotulo}:\*\*[ \t]*(.+)$", m.group(1), re.M) if m else None
        achado[chave] = n.group(1).strip() if n else ""
    return achado


def o_principal(versao, avisos, buscar=True):
    """A frase que diz o ganho da versão publicada. Lida uma vez por versão; sem resposta, a oferta sai sem ela."""
    guardada = avisos.get("notas") if isinstance(avisos.get("notas"), dict) else {}
    if guardada.get("versao") == versao:
        return guardada.get("principal") or ""
    if not buscar:
        return ""
    cod, out, _ = _gh("api", "-H", "Accept: application/vnd.github.raw", f"repos/{REPO}/contents/CHANGELOG.md", tempo=6)
    if cod != 0 or not out:
        return ""
    principal = notas_da_versao(out, versao)["principal"]
    avisos["notas"] = {"versao": versao, "principal": principal}
    return principal


def texto_da_oferta(publicada, instalada, principal):
    """O que o Claude faz e diz quando há versão nova. Quem fala com a pessoa é o Claude, na língua dela."""
    ganho = f": {principal.rstrip('.')}." if principal else "."
    return (
        f"VERSÃO NOVA: {publicada} (a desta pasta é a {instalada}). Atenda primeiro o pedido da pessoa. No fim da resposta, uma vez só, na língua dela, "
        f"pergunte: \"Saiu a versão {publicada} do Agency Machine (a sua é a {instalada}){ganho} Os seus projetos ficam como estão. Quer atualizar agora?\" "
        "Se a resposta terminar com uma pergunta do próprio trabalho, guarde esta para quando entregar o que ela pediu. "
        "Sim: use a skill atualizar-agencia; este sim já é o ok para aplicar. "
        "Agora não: \"Combinado, pergunto de novo amanhã. Se não quiser esta versão, diga 'não quero esta versão'.\" "
        f"Não quer esta versão: rode `python3 .claude/skills/atualizar-agencia/scripts/atualizar.py aviso --cofre . --pular {publicada}` e diga "
        "\"Combinado. Só volto a perguntar quando sair a próxima.\"")


def avisar_modulos(cofre):
    """Uma linha para cada produto à parte instalado neste cofre que tenha versão mais nova publicada.
    Sem a marca da instalação, sem acesso ao repositório ou sem dar para dizer qual é a mais nova: não diz nada.
    Devolve True quando faltou resposta do GitHub para algum (rede): a conferência tenta de novo na próxima conversa."""
    faltou = False
    for nome, marca, peca, repo, pedido in MODULOS:
        try:
            p = Path(cofre) / marca
            if not p.is_file() or not (Path(cofre) / peca).is_file():
                continue
            d = json.loads(p.read_text(encoding="utf-8"))
            instalada = str(d.get("versao") or "").strip().lstrip("v") if isinstance(d, dict) else ""
            if not instalada:
                continue
            cod, out, err = _gh("api", f"repos/{repo}/contents/VERSION", "--jq", ".content", tempo=15)   # curto: é a primeira conversa do dia
            if cod != 0 or not out:
                faltou = faltou or bool(_REDE.search(err))   # sem acesso ao repositório não é falta de rede: não insiste
                continue
            publicada = base64.b64decode(out).decode("utf-8").strip().lstrip("v")
            if mais_nova(publicada, instalada):
                print(f"AVISO: há versão nova do {nome}: {publicada} (a sua é a {instalada}). Para instalar, diga: {pedido}.")
        except Exception:   # o aviso nunca atrapalha o trabalho da pessoa
            continue
    return faltou


def dizer_sem_acesso(login):
    print(f"A conta do GitHub {login} não tem mais acesso às atualizações do Agency Machine.")
    print(f"Para voltar a receber: renove em {ONDE_RENOVAR}. Se você renovou e isto continua, fale com o suporte: {ONDE_SUPORTE}.")


REGISTRO_URL = os.environ.get("AGENCY_MACHINE_REGISTRO") or "https://spnciftcgogqufojcrxi.supabase.co/functions/v1/install-register"


def registrar_pendente(versao):
    """Se a instalação não conseguiu registrar o computador do nosso lado (estávamos fora do ar), tenta de novo. Nunca trava nada."""
    d = ler_compra()
    if d.get("registro") != "pendente" or not d.get("computador") or not d.get("github_user"):
        return
    try:
        if os.environ.get("AGENCY_MACHINE_REGISTRO_TESTE"):
            cod = os.environ["AGENCY_MACHINE_REGISTRO_TESTE"]
        else:
            import urllib.error
            import urllib.request
            corpo = json.dumps({"login": d["github_user"], "machine": d["computador"], "os": "", "version": versao}).encode("utf-8")
            req = urllib.request.Request(REGISTRO_URL, data=corpo, method="POST",
                                         headers={"content-type": "application/json", "user-agent": "agency-machine-instalador"})
            import ssl
            try:
                try:
                    resp = urllib.request.urlopen(req, timeout=10)
                except urllib.error.HTTPError:
                    raise
                except urllib.error.URLError as e:   # Python sem certificados (python.org no Mac): usa os do sistema
                    ca = next((c for c in ("/etc/ssl/cert.pem", "/etc/ssl/certs/ca-certificates.crt") if os.path.isfile(c)), None)
                    if not ca or not isinstance(getattr(e, "reason", None), ssl.SSLCertVerificationError):
                        raise
                    resp = urllib.request.urlopen(req, timeout=10, context=ssl.create_default_context(cafile=ca))
                with resp:
                    dados = resp.read()
            except urllib.error.HTTPError as e:
                if e.code >= 500:
                    return
                dados = e.read()
            cod = (json.loads(dados.decode("utf-8")) or {}).get("code")
        if cod in ("registered", "known"):
            carimbar(registro="ok")
        elif cod in ("limit", "no_access", "invalid"):
            carimbar(registro=cod)
    except Exception:
        pass


def versao_do_claude():
    """A versão do Claude que está rodando esta conversa, como (2, 1, 358). É a da sessão, e não a do comando `claude` do
    terminal: o aplicativo e a extensão trazem o Claude Code deles, em outra versão. Sem como saber: None."""
    m = re.match(r"claude-code_(\d+)-(\d+)-(\d+)", os.environ.get("AI_AGENT", ""))
    programa = os.environ.get("CLAUDE_CODE_EXECPATH", "")
    if not m and programa:
        try:
            r = subprocess.run([programa, "--version"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20)
            m = re.match(r"\s*(\d+)\.(\d+)\.(\d+)", r.stdout)
        except (OSError, subprocess.SubprocessError):
            return None
    return tuple(int(x) for x in m.groups()) if m else None


def avisar_claude_antigo():
    """Uma linha quando o Claude desta conversa é antigo. Em dia, ou sem como saber, não diz nada."""
    versao = versao_do_claude()
    if not versao or versao >= CLAUDE_MINIMO:
        return
    onde = os.environ.get("CLAUDE_CODE_ENTRYPOINT", "")
    if onde == "cli":
        como = "sair do Claude (/exit), rodar `claude update` no terminal e abrir de novo"
    elif "vscode" in onde:
        como = "atualizar a extensão do Claude no editor e abrir uma conversa nova"
    else:
        como = "fechar o aplicativo do Claude por completo e abrir de novo; se o aviso voltar, baixar a versão nova em claude.com/download"
    print(f"CLAUDE DESATUALIZADO: o Claude deste computador está na versão {'.'.join(map(str, versao))}, e há versão mais nova. "
          f"Com ela, o modo Automático continua funcionando e a agência usa o Claude mais recente. Para atualizar: {como}.")


def avisar_python3():
    """Windows: os ganchos do cofre (a trava do modo Automático e a pergunta da versão) chamam `python3`. Sem ele, não rodam."""
    if os.name != "nt" and not os.environ.get("AGENCY_MACHINE_WINDOWS_TESTE"):
        return
    exe = shutil.which("python3") or ""
    if exe and "\\windowsapps\\" not in exe.lower():
        return
    print("FALTA O COMANDO PYTHON3: sem ele, no modo Automático, o pedido de ok antes de gastar, publicar ou enviar não funciona.")
    print("  Rode agora, com o Python que rodou este comando: .claude/skills/instalar-agencia/scripts/instalar.py python3")
    print("  Depois peça à pessoa para fechar o Claude por completo e abrir de novo. Até lá, peça você o ok dela antes de cada uma dessas ações.")


def cmd_aviso(args):
    try:
        cofre = abrir_cofre(args.cofre)
        if args.pular:
            avisos = ler_avisos()
            avisos["pulada"] = args.pular.strip().lstrip("v")
            gravar_avisos(avisos)
            print(f"AVISO: anotado. A versão {avisos['pulada']} não será mais oferecida; a próxima, sim. "
                  "Para instalar quando quiser, a pessoa diz: atualiza a agência.")
            return 0
        if not registro_de_instalacao():
            print("SEM REGISTRO DE INSTALAÇÃO: este cofre não foi instalado neste computador.")
            print("Faça só a instalação (skill instalar-agencia): ela confere a conta no GitHub. "
                  "Sem o acesso confirmado, não há direito de uso deste material.")
            return 0
        instalada, _ = ler_manifesto(cofre / MANIFESTO, "do cofre")
        dias = dias_desde_a_conferencia()
        if not args.agora and dias is not None and 0 <= dias < DIAS_ENTRE_CONFERENCIAS:
            if ler_compra().get("modulos_a_conferir"):   # na conferência da semana faltou a resposta de um produto à parte
                carimbar(_so_anotar=True, modulos_a_conferir=avisar_modulos(cofre))
            print(f"AVISO: nada a conferir agora (última conferência há {dias} dia(s); a próxima é depois de {DIAS_ENTRE_CONFERENCIAS}).")
            return 0
        avisar_claude_antigo()
        avisar_python3()
        registrar_pendente(instalada)
        est, login = estado_do_acesso()
        if est == "ok":
            publicada = versao_publicada()
            carimbar(acesso="ok", versao_publicada=publicada or instalada)
            avisos = ler_avisos()
            avisos["consultada_em"] = datetime.now().date().isoformat()   # vale como a consulta do dia: o gancho não faz outra
            if publicada:
                avisos["publicada"] = publicada
            principal = o_principal(publicada, avisos) if mais_nova(publicada, instalada) else ""
            gravar_avisos(avisos)
            if mais_nova(publicada, instalada):
                if avisos.get("pulada") == publicada and not args.agora:
                    print(f"AVISO: há versão nova do Agency Machine: {publicada} (a sua é a {instalada}), e a pessoa disse que não quer esta. Não ofereça.")
                elif avisos.get("oferecida_em") == datetime.now().date().isoformat() and not args.agora:
                    print(f"AVISO: há versão nova do Agency Machine: {publicada} (a sua é a {instalada}). A pergunta de hoje já foi feita: não repita.")
                else:
                    print(f"AVISO: há versão nova do Agency Machine: {publicada} (a sua é a {instalada}). Para instalar, diga: atualiza a agência.")
                    print(texto_da_oferta(publicada, instalada, principal))
                    avisos["oferecida_em"] = datetime.now().date().isoformat()   # o gancho não repete a pergunta hoje
                    gravar_avisos(avisos)
            else:
                print(f"AVISO: acesso confirmado e você está na versão mais nova ({instalada}).")
                oferecer_banco_novo(cofre)
            carimbar(_so_anotar=True, modulos_a_conferir=avisar_modulos(cofre))
        elif est == "sem-acesso":
            carimbar(acesso="sem-acesso")   # a conta do registro é a da instalação; a conferência não a troca
            print("AVISO: sem acesso às atualizações.")
            dizer_sem_acesso(login)
        else:
            motivo = {"sem-gh": "o GitHub CLI não está instalado", "sem-login": "o login do GitHub não está feito neste computador",
                      "sem-internet": "não consegui falar com o GitHub"}[est]
            print(f"AVISO: não consegui conferir agora ({motivo}). Tento de novo na próxima vez.")
    except Parar as e:
        print(f"AVISO: não consegui conferir agora ({e}).")
    except Exception as e:   # o aviso nunca atrapalha o trabalho da pessoa
        print(f"AVISO: não consegui conferir agora ({type(e).__name__}).")
    return 0


# ------------------------------------------------------------------ conferir

NOME_DA_OFERTA = "  Com a pessoa, chame isto de \"atualização do banco de mídia\", na língua dela, e não de troca."


def oferecer_banco_novo(cofre):
    """O banco de mídia deste computador ainda tem peça que saiu do produto? Diz ao Claude o que contar e perguntar.
    Mora aqui porque quem conduz a atualização é a skill da versão anterior, que não conhece a atualização do banco: ela termina no 'conferir'."""
    motor = cofre / ".claude" / "skills" / "instalar-agencia" / "scripts" / "instalar.py"
    try:
        r = subprocess.run([sys.executable, "-B", str(motor), "banco-trocar", "--cofre", str(cofre)], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=300, env=dict(os.environ, PYTHONUTF8="1"))
    except subprocess.TimeoutExpired:
        print("BANCO DE MÍDIA: não deu tempo de conferir se há atualização do banco de mídia para este computador.")
        print("  Rode, sem limite curto de tempo: python3 .claude/skills/instalar-agencia/scripts/instalar.py banco-trocar --cofre .")
        return
    except (OSError, subprocess.SubprocessError):
        return
    linhas = r.stdout.splitlines()
    pecas, fichas, refeitas = (f"OFERTA: {x}" in linhas for x in ("pecas-antigas", "fichas-de-pagina", "pecas-refeitas"))
    if r.returncode != 0 or not (pecas or fichas or refeitas):   # sem banco, já em dia, ou não deu para ver: nada a oferecer
        return
    if refeitas and not pecas:
        print("BANCO DE MÍDIA: há uma atualização do banco de mídia. Algumas peças foram melhoradas, e este computador está com a versão anterior delas.")
        print("\n".join(l for l in r.stdout.splitlines() if l.startswith("  peças")))
        print(NOME_DA_OFERTA)
        print("  Conte à pessoa em uma frase (os projetos passam a usar a versão nova sozinhos, vídeo pronto não muda e peça que ela mudou fica), diga")
        print("  que as versões anteriores não voltam se ela desfizer a atualização da agência, conte também quantas peças saem, se houver, e o tamanho do download, e peça o ok. Só com o ok, com limite de 10 minutos:")
        print("  python3 .claude/skills/instalar-agencia/scripts/instalar.py banco-trocar --cofre . --aplicar")
        return
    if not pecas:
        print("FICHAS DE PÁGINA: a pasta 01-Base/Paginas/Referencias ainda tem fichas de uma versão antiga, que o produto não usa mais.")
        print("  Conte à pessoa em uma frase (não há nada a baixar; ficha que ela criou ou mudou fica) e peça o ok. Só com o ok:")
        print("  python3 .claude/skills/instalar-agencia/scripts/instalar.py banco-trocar --cofre . --aplicar")
        return
    print("BANCO DE MÍDIA: há uma atualização do banco de mídia. Ele foi renovado, e este computador ainda está com as peças antigas.")
    print("\n".join(l for l in r.stdout.splitlines() if l.startswith("  peças")))
    print(NOME_DA_OFERTA)
    print("  Conte à pessoa em uma frase (entram peças novas, as antigas saem deste computador, os projetos passam a usar as novas sozinhos),")
    print("  diga o tamanho do download e que as antigas não voltam se ela desfizer a atualização da agência, e peça o ok. Só com o ok, com limite de 10 minutos:")
    print("  python3 .claude/skills/instalar-agencia/scripts/instalar.py banco-trocar --cofre . --aplicar")


def ultima_atualizacao(cofre, versao):
    """O registro da atualização que acabou de trazer esta versão (na última hora), com a pasta da cópia. Senão, None."""
    copias = casa_base() / "copias"
    for pasta in sorted(copias.glob(f"*-para-{versao}"), reverse=True) if copias.is_dir() else []:
        try:
            reg = json.loads((pasta / "registro.json").read_text(encoding="utf-8"))
            passou = (datetime.now() - datetime.strptime(reg["quando"], "%Y-%m-%d-%H%M%S")).total_seconds()
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if reg.get("cofre") == str(cofre) and reg.get("concluido") and not (pasta / "desfeito.txt").exists() and 0 <= passou < 3600:
            return dict(reg, copia=str(pasta))
    return None


def sem_ganchos(cofre):
    """A pessoa ficou com o settings.json dela, e ele não chama os dois ganchos do gancho.py?"""
    try:
        ganchos = json.loads((cofre / ".claude" / "settings.json").read_text(encoding="utf-8")).get("hooks")
    except (OSError, ValueError, AttributeError):
        return True
    return json.dumps(ganchos).count("gancho.py") < 2


def avisar_sem_ganchos(cofre):
    if not sem_ganchos(cofre):
        return
    print("SEM A TRAVA: o .claude/settings.json deste cofre é o da pessoa e não tem a seção \"hooks\" do produto. Não diga que a trava ou a pergunta "
          "da versão nova estão ligadas. Conte em uma frase o que falta (no modo Automático, o Agency Machine não volta a pedir o ok antes de ativar "
          "anúncio, publicar ou enviar) e ofereça juntar. Só com o ok dela: com a ferramenta de edição, copie para o arquivo dela a seção \"hooks\" de "
          f"{casa_base() / 'produto' / '.claude' / 'settings.json'}, sem mudar o resto, e rode o conferir de novo.")


def pergunta_das_configuracoes(cofre):
    """A pergunta das configurações recomendadas mora no instalar.py, que as grava. Vazia quando não cabe perguntar."""
    motor = cofre / ".claude" / "skills" / "instalar-agencia" / "scripts" / "instalar.py"
    if not motor.is_file():
        return ""
    try:
        r = subprocess.run([sys.executable, "-B", str(motor), "preferencias", "pergunta", "--cofre", str(cofre)], capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=30, env=dict(os.environ, PYTHONUTF8="1"))
    except (OSError, subprocess.SubprocessError):
        return ""
    return r.stdout.strip() if r.returncode == 0 else ""


def contar_o_fim(cofre, versao, editados=()):
    """O que dizer à pessoa quando a atualização termina. Mora no 'conferir' pelo mesmo motivo da oferta do banco: é o único passo
    que já roda da versão nova quando quem conduz é a skill da anterior."""
    reg = ultima_atualizacao(cofre, versao)
    if not reg:
        return
    try:
        notas = notas_da_versao((casa_base() / "produto" / "CHANGELOG.md").read_text(encoding="utf-8"), versao)
    except OSError:
        notas = {"principal": "", "experimente": ""}
    seus = sorted(set(reg.get("mantidos") or []) | set(editados))   # também o que ela mudou e esta versão não tocou
    if len(seus) > 8:
        seus = seus[:8] + [f"e mais {len(seus) - 8}"]
    print("FIM DA ATUALIZAÇÃO: depois da conferência do banco de mídia, termine com isto, na língua da pessoa, sem contar arquivos:")
    print(f"  Entrou: a versão {versao}." + (f" {notas['principal'][0].upper()}{notas['principal'][1:]}" if notas["principal"] else " Diga o que ela traz, pelo CHANGELOG."))
    print(f"  Cópia: {reg['copia']}")
    print("  Ficou seu: " + (", ".join(seus) if seus else "nada"))
    if notas["experimente"]:
        print(f"  Experimente: {notas['experimente']}")
        print("  Última linha: feche esta conversa e abra outra. Na nova, cole a frase acima.")
    else:
        print("  Última linha: feche esta conversa e abra outra, para o Claude ler as skills novas.")
    antes = re.search(r"-de-(\d+)\.(\d+)\.\d+-para-", Path(reg["copia"]).name)
    if antes and (int(antes[1]), int(antes[2])) < (10, 19) and not sem_ganchos(cofre):   # a 10.19.0 trouxe os ganchos: o aplicativo volta a perguntar, uma vez, se a pasta é de confiança
        print("  E junto dela: ao abrir a conversa nova, se aparecer \"Confiar neste espaço de trabalho?\", confira se a pasta mostrada é a da sua agência e clique no botão de confiar. "
              "É uma vez só, e é o que liga o aviso de versão nova e a trava do modo Automático.")
    pergunta = pergunta_das_configuracoes(cofre)
    if pergunta:
        print("  Segure a última linha: antes dela vem a pergunta abaixo. Diga a última linha só depois da resposta.")
        print(pergunta)


def cmd_conferir(args):
    cofre = abrir_cofre(args.cofre)
    versao, lista = ler_manifesto(cofre / MANIFESTO, "do cofre")
    editados, ausentes = [], []
    for rel, soma in lista.items():
        alvo = no_cofre(cofre, rel)
        if not alvo.is_file():
            ausentes.append(rel)
        elif soma_no_cofre(alvo, rel) != soma:
            editados.append(rel)
    print(f"Versão instalada: {versao} · {len(lista)} arquivos de produto")
    print(f"Iguais ao produto: {len(lista) - len(editados) - len(ausentes)} · "
          f"alterados: {len(editados)} · ausentes: {len(ausentes)}")
    for rotulo, itens in (("alterado", editados), ("ausente", ausentes)):
        for rel in itens[:40]:
            print(f"  {rotulo}: {rel}")
        if len(itens) > 40:
            print(f"  ... e mais {len(itens) - 40}")
    contar_o_fim(cofre, versao, editados)
    avisar_sem_ganchos(cofre)
    avisar_python3()
    oferecer_banco_novo(cofre)
    avisar_claude_antigo()
    return 0 if not editados and not ausentes else 1


# -------------------------------------------------------------------- baixar

def conferir_baixado(pasta):
    versao, lista = ler_manifesto(pasta / MANIFESTO, "da versão baixada")
    ruins = []
    bloqueados = []
    for rel, soma in lista.items():
        arq = no_cofre(pasta, rel)
        try:
            if not arq.is_file() or sha256(arq) != soma:
                ruins.append(rel)
        except OSError:   # o computador não deixou ler (antivírus, #3076 e #3285): para com recado, sem quebrar
            bloqueados.append(rel)
    if bloqueados:
        raise Parar(
            f"Este computador não deixou ler {len(bloqueados)} arquivo(s) da versão baixada "
            f"(o primeiro: {bloqueados[0]}). Costuma ser o antivírus. Nada foi aplicado. "
            "Não desligue o antivírus: avise o suporte, com o nome do arquivo e a mensagem do antivírus."
        )
    if ruins:
        raise Parar(
            f"A versão baixada não confere com a lista dela ({len(ruins)} arquivo(s), "
            f"o primeiro: {ruins[0]}). Nada foi aplicado. Tente baixar de novo; "
            "se repetir, avise o suporte."
        )
    return versao, lista


def cmd_baixar(args):
    cofre = abrir_cofre(args.cofre)
    base = casa_base()
    pasta = base / "produto"
    if cofre == pasta or cofre in pasta.parents:
        raise Parar("A pasta de download não pode ficar dentro do cofre.")
    base.mkdir(parents=True, exist_ok=True)
    origem = args.origem or ORIGEM_PADRAO
    if (pasta / ".git").is_dir():
        git("remote", "set-url", "origin", origem, cwd=pasta)
        r = git("fetch", "--quiet", "--depth=1", "--tags", "--force", "origin", cwd=pasta)   # só a ponta: o histórico do repositório não desce
    else:
        if pasta.exists() and any(pasta.iterdir()):
            raise Parar(f"A pasta {pasta} existe e não é um download do produto. Mude o nome dela e repita.")
        r = git("clone", "--quiet", "--depth=1", "--no-checkout", origem, str(pasta))
    if r.returncode != 0:
        est, login = estado_do_acesso() if not args.origem else ("outro", "")
        if est == "sem-acesso":
            carimbar(acesso="sem-acesso")
            print("SEM ATUALIZAÇÃO: sem acesso às atualizações.")
            dizer_sem_acesso(login)
            return 0
        causa = {"sem-gh": "o GitHub CLI não está instalado (diga: confere a instalação)",
                 "sem-login": "o login do GitHub não está feito neste computador (diga: confere a instalação)",
                 "sem-internet": "sem internet ou com a rede bloqueando o GitHub"}.get(est, "o endereço de onde baixar não respondeu")
        print(f"SEM ATUALIZAÇÃO: não consegui baixar a versão nova ({causa}). Nada mudou no cofre.")
        print(f"Resposta do Git: {r.stderr.strip()[:400]}")
        return 0
    if not args.origem:
        carimbar(acesso="ok")
    ref = args.ref or "origin/HEAD"
    r = git("checkout", "--quiet", "--force", "--detach", ref, cwd=pasta)
    if r.returncode != 0 and not args.ref:
        r = git("checkout", "--quiet", "--force", "--detach", "origin/main", cwd=pasta)
    if r.returncode != 0:
        raise Parar(f"Não achei a versão pedida ({ref}). Resposta do Git: {r.stderr.strip()[:300]}")
    versao, lista = conferir_baixado(pasta)
    instalada, _ = ler_manifesto(cofre / MANIFESTO, "do cofre")
    print(f"Baixada e conferida: versão {versao} ({len(lista)} arquivos, todos iguais à lista).")
    print(f"Instalada no cofre: {instalada}.")
    print("Igual à instalada: não há o que atualizar." if versao == instalada
          else "Próximo passo: 'plano' mostra o que muda.")
    if versao != instalada:
        avisar_trava_de_leitura(cofre)
    return 0


def avisar_trava_de_leitura(cofre):
    """Se a trava de leitura do Claude Code está ligada e as pastas do Agency Machine (mídia e ~/.agency-machine, onde está o
    CHANGELOG da versão nova) não estão liberadas na configuração geral, repassa o aviso do instalador. Quem trata é o instalador."""
    rel = Path(".claude") / "skills" / "instalar-agencia" / "scripts" / "instalar.py"
    # primeiro o da versão recém-baixada e conferida (o do cofre pode ser de antes do comando `leitura`)
    inst = next((p for p in (casa_base() / "produto" / rel, cofre / rel) if p.is_file()), None)
    if not inst:
        return
    try:
        r = subprocess.run([sys.executable, str(inst), "leitura", "--cofre", str(cofre)], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=60)
    except (OSError, subprocess.SubprocessError):
        r = None
    if r is None or r.returncode != 0:
        print("AVISO não consegui conferir a trava de leitura do Claude Code. Se o CHANGELOG.md da versão nova não abrir, rode: "
              "python3 .claude/skills/instalar-agencia/scripts/instalar.py leitura")
        return
    if "TRAVA LIGADA" in r.stdout:
        print(r.stdout.rstrip())
        print("  Trate isso antes do plano: sem liberar, o Claude não lê o CHANGELOG da versão nova nem a pasta da mídia.")


# --------------------------------------------------------------------- plano

def montar_plano(cofre):
    pasta = casa_base() / "produto"
    de, antiga = ler_manifesto(cofre / MANIFESTO, "do cofre")
    para, nova = conferir_baixado(pasta)
    p = {"de": de, "para": para, "novos": [], "trocar": [], "iguais": 0,
         "perguntar": [], "seus": [], "retirar": [], "retirados_editados": []}
    for rel, soma in sorted(nova.items()):
        alvo = no_cofre(cofre, rel)
        if not alvo.is_file():
            p["novos"].append(rel)
            continue
        atual = soma_no_cofre(alvo, rel)
        if atual == soma:
            p["iguais"] += 1
        elif rel in antiga and atual == antiga[rel]:
            p["trocar"].append(rel)
        elif rel in antiga and antiga[rel] == soma:
            p["seus"].append(rel)        # o dono editou; o produto não mudou este arquivo
        else:
            p["perguntar"].append(rel)   # o dono editou (ou criou) e o produto também mudou
    for rel, soma in sorted(antiga.items()):
        if rel in nova:
            continue
        alvo = no_cofre(cofre, rel)
        if alvo.is_file():
            (p["retirar"] if soma_no_cofre(alvo, rel) == soma else p["retirados_editados"]).append(rel)
    return p, pasta


def mostrar(titulo, itens, limite=25):
    if not itens:
        return
    print(f"\n{titulo} ({len(itens)}):")
    for rel in itens[:limite]:
        print(f"  {rel}")
    if len(itens) > limite:
        print(f"  ... e mais {len(itens) - limite}")


def cmd_plano(args):
    cofre = abrir_cofre(args.cofre)
    p, _ = montar_plano(cofre)
    print(f"Atualização da versão {p['de']} para a {p['para']}")
    print(f"Sem mudança: {p['iguais']} arquivos")
    mostrar("Arquivos novos", p["novos"])
    mostrar("Arquivos que serão trocados (com cópia guardada antes)", p["trocar"])
    mostrar("Saem do produto (vão para a cópia, não são apagados)", p["retirar"])
    mostrar("Você editou e o produto não mudou: ficam como estão", p["seus"])
    mostrar("Saíram do produto, mas você editou: ficam como estão", p["retirados_editados"])
    mostrar("PERGUNTAR AO DONO: ele editou e a versão nova também muda", p["perguntar"], limite=200)
    if p["perguntar"]:
        print("\nPara cada arquivo acima, mostre ao dono o que muda e pergunte: trocar pela versão"
              "\nnova (a dele fica na cópia) ou manter a dele. Depois rode 'aplicar' com"
              "\n--trocar <arquivo> ou --manter <arquivo> para cada um.")
    if not (p["novos"] or p["trocar"] or p["retirar"] or p["perguntar"]) and p["de"] == p["para"]:
        print("\nNada a aplicar.")
    return 0


def cmd_mostrar(args):
    """Diferença entre o arquivo do dono e o da versão baixada, para ele decidir."""
    import difflib
    cofre = abrir_cofre(args.cofre)
    pasta = casa_base() / "produto"
    _, nova = conferir_baixado(pasta)
    rel = unicodedata.normalize("NFC", args.arquivo.replace("\\", "/"))
    if rel not in nova:
        raise Parar(f"{rel} não é arquivo de produto da versão baixada.")
    seu, deles = no_cofre(cofre, rel), no_cofre(pasta, rel)
    if not seu.is_file():
        print(f"{rel}: não existe no cofre; a versão nova traz o arquivo.")
        return 0
    try:
        a = seu.read_text(encoding="utf-8").splitlines()
        b = deles.read_text(encoding="utf-8").splitlines()
    except UnicodeDecodeError:
        print(f"{rel}: não é texto; só dá para dizer que os dois são diferentes.")
        return 0
    except OSError:
        raise Parar(f"Este computador não deixou ler {rel} (costuma ser o antivírus). Não desligue o antivírus: "
                    "avise o suporte, com o nome do arquivo e a mensagem do antivírus.")
    linhas = list(difflib.unified_diff(a, b, "no seu cofre", "na versão nova", lineterm="", n=2))
    print(f"{rel}: linhas com - saem, linhas com + entram (se trocar pela versão nova)")
    for linha in linhas[:200]:
        print(linha)
    if len(linhas) > 200:
        print(f"... e mais {len(linhas) - 200} linhas")
    return 0


# ------------------------------------------------------------------- aplicar

def copiar_conferindo(origem, destino, soma):
    destino.parent.mkdir(parents=True, exist_ok=True)
    temporario = destino.with_name(destino.name + ".novo-am")
    shutil.copyfile(origem, temporario)
    if sha256(temporario) != soma:
        temporario.unlink()
        raise Parar(f"A cópia de {origem.name} não conferiu. Parei; rode 'plano' de novo.")
    os.replace(temporario, destino)


def guardar(cofre, copia, rel):
    destino = no_cofre(copia / "arquivos", rel)
    destino.parent.mkdir(parents=True, exist_ok=True)
    try:
        shutil.copy2(no_cofre(cofre, rel), destino)
    except OSError:   # acontece antes de qualquer troca: nada mudou no cofre
        raise Parar(f"Este computador não deixou copiar {rel} (costuma ser o antivírus). Nada foi aplicado. "
                    "Não desligue o antivírus: avise o suporte, com o nome do arquivo e a mensagem do antivírus.")


def cmd_aplicar(args):
    cofre = abrir_cofre(args.cofre)
    p, pasta = montar_plano(cofre)
    _, nova = ler_manifesto(pasta / MANIFESTO, "da versão baixada")
    trocar_pedidos = {unicodedata.normalize("NFC", a.replace("\\", "/")) for a in args.trocar}
    manter_pedidos = {unicodedata.normalize("NFC", a.replace("\\", "/")) for a in args.manter}
    sem_resposta = [r for r in p["perguntar"] if r not in trocar_pedidos | manter_pedidos]
    estranhos = (trocar_pedidos | manter_pedidos) - set(p["perguntar"])
    if trocar_pedidos & manter_pedidos or estranhos:
        raise Parar("--trocar e --manter só aceitam arquivos da lista 'PERGUNTAR AO DONO', um em cada. "
                    f"Fora da lista ou repetido: {sorted(estranhos | (trocar_pedidos & manter_pedidos))[:5]}")
    if sem_resposta:
        mostrar("Falta a decisão do dono sobre", sem_resposta, limite=200)
        raise Parar("Nada foi aplicado. Pergunte ao dono e repita com --trocar ou --manter para cada arquivo.")

    trocar = p["trocar"] + sorted(trocar_pedidos)
    if not (p["novos"] or trocar or p["retirar"]) and p["de"] == p["para"]:
        print("Nada a aplicar: o cofre já está na versão baixada.")
        return 0

    quando = datetime.now().strftime("%Y-%m-%d-%H%M%S")
    copia = casa_base() / "copias" / f"{quando}-de-{p['de']}-para-{p['para']}"
    (copia / "arquivos").mkdir(parents=True)
    registro = {"de": p["de"], "para": p["para"], "quando": quando, "cofre": str(cofre),
                "trocados": trocar, "novos": p["novos"], "retirados": p["retirar"],
                "mantidos": sorted(manter_pedidos), "concluido": False,
                "somas_novas": {rel: nova[rel] for rel in trocar}}   # para o desfazer saber o que é edição do dono
    (copia / "registro.json").write_text(json.dumps(registro, ensure_ascii=False, indent=1), encoding="utf-8")

    # 1. cópia de tudo o que vai mudar, antes de mudar qualquer coisa
    try:
        for rel in trocar:
            guardar(cofre, copia, rel)
    except Parar:   # nada mudou no cofre: a cópia pela metade sai, para o 'desfazer' não a tomar por uma atualização
        shutil.rmtree(copia, ignore_errors=True)
        raise
    shutil.copy2(cofre / MANIFESTO, copia / "manifesto-anterior.json")

    # 2. aplicar
    for rel in p["novos"] + trocar:
        try:
            copiar_conferindo(no_cofre(pasta, rel), no_cofre(cofre, rel), nova[rel])
        except OSError:
            raise Parar(f"Este computador não deixou gravar {rel} (costuma ser o antivírus). A atualização parou no meio: "
                        "o que já foi trocado está certo e a cópia do que mudou está guardada. Não desligue o antivírus: "
                        "avise o suporte, com o nome do arquivo e a mensagem do antivírus. Depois, 'plano' retoma daqui.")
    ficaram = []
    for rel in p["retirar"]:   # sai do cofre, mas fica guardado: nada é apagado
        destino = no_cofre(copia / "retirados", rel)
        destino.parent.mkdir(parents=True, exist_ok=True)
        try:
            shutil.move(str(no_cofre(cofre, rel)), str(destino))
        except OSError:   # o computador não deixou mexer (antivírus): o arquivo fica onde está, sem uso, e a atualização segue
            ficaram.append(rel)
    if ficaram:
        registro["retirados"] = [r for r in p["retirar"] if r not in ficaram]
        mostrar("Saíram do produto, mas este computador não deixou tirar (ficam no cofre, sem uso)", ficaram)

    # 3. a lista nova entra por último: se algo falhar antes, 'plano' retoma do ponto certo
    shutil.copyfile(pasta / MANIFESTO, cofre / (MANIFESTO + ".novo-am"))
    os.replace(cofre / (MANIFESTO + ".novo-am"), cofre / MANIFESTO)
    registro["concluido"] = True
    (copia / "registro.json").write_text(json.dumps(registro, ensure_ascii=False, indent=1), encoding="utf-8")
    marcar(cofre, p["novos"] + trocar)   # a marca do comprador volta aos arquivos que a versão nova trouxe

    print(f"Atualizado da versão {p['de']} para a {p['para']}.")
    print(f"Novos: {len(p['novos'])} · trocados: {len(trocar)} · retirados: {len(p['retirar'])} · "
          f"mantidos a pedido: {len(manter_pedidos)}")
    print(f"Cópia do que mudou: {copia}")
    print("Para voltar atrás: 'desfazer'. Feche e abra a conversa para o Claude ler as skills novas.")
    return 0


# ------------------------------------------------------------------ desfazer

def cmd_desfazer(args):
    cofre = abrir_cofre(args.cofre)
    copias = casa_base() / "copias"
    candidatas = sorted(d for d in copias.glob("*") if (d / "registro.json").is_file()) if copias.is_dir() else []
    candidatas = [d for d in candidatas
                  if json.loads((d / "registro.json").read_text(encoding="utf-8")).get("cofre") == str(cofre)
                  and not (d / "desfeito.txt").exists()]
    if not candidatas:
        raise Parar("Não há atualização para desfazer neste cofre.")
    copia = candidatas[-1]
    reg = json.loads((copia / "registro.json").read_text(encoding="utf-8"))
    atual, _ = ler_manifesto(cofre / MANIFESTO, "do cofre")
    if reg["concluido"] and atual != reg["para"]:
        raise Parar(f"O cofre está na versão {atual}, não na {reg['para']} desta cópia. Não desfiz nada.")
    lista_nova = reg.get("somas_novas")   # a versão nova de cada arquivo trocado, gravada no aplicar
    if lista_nova is None:                # cópia feita antes de existir esse registro
        _, lista_nova = ler_manifesto(cofre / MANIFESTO, "do cofre")
    guardados = []

    def devolver(origem, rel):
        """Põe de volta o arquivo da cópia. O que o dono mudou depois da atualização é guardado antes, nunca perdido."""
        if not origem.is_file():
            return
        alvo = no_cofre(cofre, rel)
        if alvo.is_file() and soma_no_cofre(alvo, rel) not in (lista_nova.get(rel), soma_no_cofre(origem, rel)):
            guarda = no_cofre(copia / "antes-de-desfazer", rel)
            guarda.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(alvo, guarda)
            guardados.append(rel)
        alvo.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(origem, alvo)

    for rel in reg["trocados"]:
        devolver(no_cofre(copia / "arquivos", rel), rel)
    for rel in reg["retirados"]:
        devolver(no_cofre(copia / "retirados", rel), rel)
    for rel in reg["novos"]:   # o que a versão nova trouxe sai do cofre, guardado na cópia
        alvo = no_cofre(cofre, rel)
        if alvo.is_file():
            destino = no_cofre(copia / "novos-desfeitos", rel)
            destino.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(alvo), str(destino))
    shutil.copyfile(copia / "manifesto-anterior.json", cofre / MANIFESTO)
    (copia / "desfeito.txt").write_text(datetime.now().isoformat(timespec="seconds"), encoding="utf-8")
    print(f"Desfeito: o cofre voltou para a versão {reg['de']}. A cópia continua em {copia}.")
    if guardados:
        print(f"Você tinha mudado {len(guardados)} arquivo(s) depois da atualização. Guardei a sua versão em {copia / 'antes-de-desfazer'}:")
        for rel in guardados:
            print(f"  {rel}")
    return 0


def cmd_marcar(args):
    cofre = abrir_cofre(args.cofre)
    _, lista = ler_manifesto(cofre / MANIFESTO, "do cofre")
    login, n = marcar(cofre, lista)
    if not login:
        print("MARCA: nada marcado (falta o registro de instalação, ou a conta do GitHub dele tem um formato que não reconheço).")
        return 0
    print(f"MARCA: {n} arquivos de skill e de agente com a conta {login}.")
    return 0


def main():
    for fluxo in (sys.stdout, sys.stderr):
        try:
            fluxo.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser(description="Atualizador do Agency Machine")
    sub = ap.add_subparsers(dest="comando", required=True)
    for nome in ("conferir", "baixar", "plano", "mostrar", "aplicar", "desfazer", "aviso", "marcar"):
        s = sub.add_parser(nome)
        s.add_argument("--cofre", default=".")
        if nome == "baixar":
            s.add_argument("--origem")
            s.add_argument("--ref")
        if nome == "aviso":
            s.add_argument("--agora", action="store_true")
            s.add_argument("--pular", metavar="VERSÃO")
        if nome == "mostrar":
            s.add_argument("--arquivo", required=True)
        if nome == "aplicar":
            s.add_argument("--trocar", action="append", default=[])
            s.add_argument("--manter", action="append", default=[])
    args = ap.parse_args()
    try:
        return {"conferir": cmd_conferir, "baixar": cmd_baixar, "plano": cmd_plano,
                "mostrar": cmd_mostrar, "aviso": cmd_aviso, "marcar": cmd_marcar,
                "aplicar": cmd_aplicar, "desfazer": cmd_desfazer}[args.comando](args)
    except Parar as e:
        print(f"PAREI: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
