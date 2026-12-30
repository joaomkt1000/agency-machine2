#!/usr/bin/env python3
"""Os dois ganchos do Agency Machine, chamados pelo Claude Code (.claude/settings.json, seção "hooks").

    gancho.py conversa   a cada mensagem da pessoa: na primeira do dia em cada conversa, diz ao Claude se há versão nova
                         para oferecer, se a conferência da semana venceu ou se cabe a dica do modo Automático
    gancho.py trava      antes de usar um conector: no modo Automático, o que gasta, publica ou envia volta a pedir o ok

Recebem o JSON do Claude Code pela entrada padrão. Qualquer falha termina calada, com código 0: um gancho nunca atrapalha
o trabalho da pessoa. O que se guarda fica em ~/.agency-machine/avisos.json.
"""
import json
import os
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

sys.dont_write_bytecode = True   # nada de __pycache__ dentro do cofre
DIAS_ENTRE_DICAS = 7
COFRE = Path(__file__).resolve().parents[4]
MOTOR = "python3 .claude/skills/atualizar-agencia/scripts/atualizar.py"

# Mensagem que não é da pessoa: tarefa agendada, aviso de tarefa e recado de outra conversa. Ninguém ali responde à oferta.
SEM_PESSOA = re.compile(r"\s*<(scheduled-task|task-notification|cross-session-message|agent-)", re.I)
PEDIDO_DE_ATUALIZAR = re.compile(r"atuali[sz]|actuali[zs]|aggiorn|\bupdat|\bupgrad", re.I)
PEDIDO_DE_CONFIGURAR = re.compile(r"configura|\bajustes|\bsettings?\b|impostazion|autom[aá]tic", re.I)   # quem já fala do assunto não precisa da dica

DICAS = {
    "cli": "Dica: no modo Automático eu paro bem menos para pedir permissão. Aperte Shift + Tab até aparecer o modo automático; se ele não aparecer, escolha o Opus mais recente. Com o Claude em dia, as próximas conversas já abrem assim. Se preferir seguir no Manual, me diga e eu não falo mais nisso.",
    "vscode": "Dica: no modo Automático eu paro bem menos para pedir permissão. Clique no seletor de modo, embaixo da caixa de mensagem, e escolha Auto. Se preferir seguir no Manual, me diga e eu não falo mais nisso.",
    "app": "Dica: no modo Automático eu paro bem menos para pedir permissão. Aperte Ctrl + Shift + M (no Mac, Cmd + Shift + M) e escolha Automático. É uma vez só nesta pasta. Se preferir seguir no Manual, me diga e eu não falo mais nisso.",
}


# ------------------------------------------------------------------ conversa

def horas_desde(texto):
    try:
        return (datetime.now() - datetime.fromisoformat(texto)).total_seconds() / 3600
    except (TypeError, ValueError):
        return None


def venceu(texto, horas):
    passou = horas_desde(texto)
    return passou is None or passou < 0 or passou >= horas   # negativo: o relógio do computador voltou


def consultar_versao(at, estado, instalada, hoje):
    """A versão publicada, com uma consulta ao GitHub por dia no computador inteiro: é o que a licença diz (seção 7).
    A tentativa que falha é a do dia. Devolve '' quando não se sabe."""
    if estado.get("consultada_em") != hoje:
        estado["consultada_em"] = hoje
        at.gravar_avisos(estado)   # antes de consultar: outra conversa aberta agora não consulta também
        publicada = at.versao_publicada(tempo=6)
        if publicada:
            estado["publicada"] = publicada
            if at.mais_nova(publicada, instalada):
                at.o_principal(publicada, estado)   # as notas vêm na mesma ocasião e ficam guardadas
    return estado.get("publicada") or ""


def dispensa_a_dica(at):
    """Quem disse não às configurações recomendadas, ou voltou atrás, não ouve a dica. Quem ouviu a pergunta há menos de uma semana também não."""
    try:
        reg = json.loads((at.casa_base() / "preferencias.json").read_text(encoding="utf-8"))
        return reg.get("resposta") == "nao" or bool(reg.get("perguntada_em")) and not venceu(reg["perguntada_em"], DIAS_ENTRE_DICAS * 24)
    except (OSError, ValueError, AttributeError):
        return False


def da_para_ligar():
    """O Automático pode estar desligado por quem administra o computador ou pela própria pessoa: aí a dica mandaria escolher o que não aparece."""
    sys.path.insert(0, str(COFRE / ".claude/skills/instalar-agencia/scripts"))
    try:
        import instalar
        return not instalar.por_que_sem_automatico(COFRE)
    except Exception:   # sem o instalador, ou com ele quebrado, a conversa da pessoa segue sem a dica
        return False


def dica_do_automatico(at, entrada, estado, hoje):
    """Uma vez por semana, enquanto a pessoa abrir conversas no Manual. Só para quando ela diz que não quer (`preferencias recusar`)."""
    if entrada.get("permission_mode") != "default" or PEDIDO_DE_CONFIGURAR.search(str(entrada.get("prompt") or "")):
        return ""
    if not venceu(estado.get("dica_em"), DIAS_ENTRE_DICAS * 24) or dispensa_a_dica(at) or not da_para_ligar():
        return ""
    estado.update(dica_em=hoje, dicas=int(estado.get("dicas") or 0) + 1)
    onde = os.environ.get("CLAUDE_CODE_ENTRYPOINT", "")
    texto = DICAS["cli" if onde == "cli" else "vscode" if "vscode" in onde else "app"]
    return ("DICA DO AUTOMÁTICO: esta conversa está no modo Manual. Depois de atender o pedido, diga no fim, uma vez só e na "
            f"língua da pessoa: \"{texto}\" Se ela disser que prefere o Manual ou que não quer mais essa dica, rode "
            "`python3 .claude/skills/instalar-agencia/scripts/instalar.py preferencias recusar` e não volte ao assunto.")


def conversa(entrada):
    mensagem = str(entrada.get("prompt") or "")
    if SEM_PESSOA.match(mensagem):
        return ""
    if os.environ.get("CLAUDE_CODE_ENTRYPOINT", "").startswith("sdk") and not os.environ.get("AGENCY_MACHINE_GANCHO_TESTE"):
        return ""   # rodada sem ninguém na tela
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import atualizar as at
    estado = at.ler_avisos()
    hoje = date.today().isoformat()
    conversas = estado.get("conversas") if isinstance(estado.get("conversas"), dict) else {}
    esta = str(entrada.get("session_id") or "")
    if conversas.get(esta) == hoje:
        return ""
    limite = (date.today() - timedelta(days=30)).isoformat()
    conversas = {k: v for k, v in conversas.items() if isinstance(v, str) and v >= limite}
    conversas[esta] = hoje
    estado["conversas"] = conversas

    dias = at.dias_desde_a_conferencia()
    if (not at.registro_de_instalacao() or dias is None or not 0 <= dias < at.DIAS_ENTRE_CONFERENCIAS
            or at.ler_compra().get("modulos_a_conferir")):
        linha = f"CONFERÊNCIA DA SEMANA: antes de responder, rode `{MOTOR} aviso --cofre .` e faça o que ele disser."
    else:
        instalada, _ = at.ler_manifesto(COFRE / at.MANIFESTO, "do cofre")
        sem_acesso = at.ler_compra().get("acesso") == "sem-acesso"   # não baixaria: a conferência da semana já contou isso à pessoa
        publicada = "" if sem_acesso else consultar_versao(at, estado, instalada, hoje)
        linha = ""
        cabe = lambda e: at.mais_nova(publicada, instalada) and e.get("pulada") != publicada and e.get("oferecida_em") != hoje
        if cabe(estado) and not (len(mensagem) < 90 and PEDIDO_DE_ATUALIZAR.search(mensagem)):   # "atualiza a agência": já é o pedido
            linha = at.texto_da_oferta(publicada, instalada, at.o_principal(publicada, estado, buscar=False))
        # A consulta demora: no meio, outra conversa pode ter perguntado, ou a pessoa pode ter pulado a versão. Vale o que está gravado agora.
        gravado = at.ler_avisos()
        estado.update({k: gravado[k] for k in ("oferecida_em", "pulada", "dica_em", "dicas") if k in gravado})
        if isinstance(gravado.get("conversas"), dict):
            estado["conversas"] = {**gravado["conversas"], **conversas}
        if linha and cabe(estado):
            estado["oferecida_em"] = hoje
        else:
            linha = ""
        linha = linha or dica_do_automatico(at, entrada, estado, hoje) or "nada a conferir agora."
    at.gravar_avisos(estado)
    return f"[Agency Machine] {linha}"


# --------------------------------------------------------------------- trava
# No modo Manual, um conector que não está liberado já pergunta. No Automático, quem decide é o verificador do Claude: aqui,
# o que gasta dinheiro, publica ou envia em nome da pessoa volta a perguntar. O texto de regra das skills não muda.
LEITURA = {"get", "list", "search", "read", "fetch", "find", "query", "describe", "check", "preview", "simulate", "estimate"}
PEDE_OK = {"activate", "publish", "boost", "refund", "send", "reply", "forward", "post", "schedule", "deploy", "deployment", "promote",
           "purchase", "buy", "pay", "payment", "charge", "transfer", "checkout", "order",
           "publicar", "postar", "agendar", "enviar", "responder", "encaminhar", "disparar", "comprar", "pagar", "reembolsar"}
CRIA = {"create", "add", "new", "criar"}
AGE = {"activate", "publish", "boost", "refund", "send", "reply", "forward", "promote", "buy", "pay"}   # na frente do nome, vence a leitura: "send_list_message" envia
ANUNCIO = {"campaign", "campaigns", "ad", "ads", "adset", "adsets", "adgroup", "adgroups"}
RELIGA = {"enable", "resume", "unpause", "launch", "start", "ativar", "ligar"}
MUDA = {"update", "set", "edit", "change", "modify", "increase", "raise", "adjust", "mudar", "alterar"}
IDENTIFICA = re.compile(r"(^|_)(ids?|type|level|name)$|^(advertiser_job|reason|explanation)$")   # campo que só diz de quem se fala


def campos(valor, nome=""):
    """Todos os campos simples do pedido, também os de dentro de listas e de texto em JSON: (nome, valor)."""
    if isinstance(valor, dict):
        for k, v in valor.items():
            yield from campos(v, str(k).lower())
    elif isinstance(valor, list):
        for v in valor:
            yield from campos(v, nome)
    else:
        if isinstance(valor, str) and valor.strip()[:1] in ("{", "["):
            try:
                yield from campos(json.loads(valor), nome)
                return
            except ValueError:
                pass
        yield nome, valor


def so_pausa(pedido):
    """O pedido só pausa? Verdadeiro quando há um status PAUSED e nada mais muda. Campo que não se conhece conta como mudança."""
    pausou = False
    for nome, valor in campos(pedido):
        if nome.endswith("status"):
            if str(valor).upper() != "PAUSED":
                return False
            pausou = True
        elif not IDENTIFICA.search(nome):
            return False
    return pausou


def nasce_pausado(pedido):
    status = [str(v).upper() for n, v in campos(pedido) if n.endswith("status")]
    return bool(status) and all(s == "PAUSED" for s in status)


def do_funil(pasta, pedido):
    """O que o pedido muda é deste funil? Só se cada número (id) dele estiver anotado nos arquivos de tráfego do funil.
    Sem número, ou com um que não está lá, a resposta é não: a trava pergunta."""
    ids = {str(v).strip() for n, v in campos(pedido) if re.search(r"(^|_)ids?$", n) and "account" not in n}
    if not ids or not all(ids):
        return False
    anotado = ""
    for arq in pasta.glob("*.md"):
        try:
            anotado += arq.read_text(encoding="utf-8") + "\n"
        except (OSError, ValueError):
            continue
    return all(re.search(rf"(?<!\w){re.escape(i)}(?!\w)", anotado) for i in ids)


def mandato_de_trafego(pedido):
    """O dono já deu o ok por escrito? O bloco do Mandato do funil dono desta campanha, com o modo automático aprovado e dentro
    do prazo (regra em gestor-trafego-machine/referencias/modos-e-mandato.md §3). Devolve '' ou o texto do bloco."""
    for arq in (COFRE / "02-Projetos").glob("*/*/3-Estrategia/Funis/*/Trafego/Estrategia.md"):
        try:
            bloco = re.search(r"^## Mandato de Tráfego.*?(?=^## |\Z)", arq.read_text(encoding="utf-8"), re.M | re.S)
        except (OSError, ValueError):
            continue
        achados = re.findall(r"^[-*]\s*(modo|status|aprovado_por|aprovado_em|valido_ate):[ \t]*([^#\n]*)", bloco.group(0) if bloco else "", re.M)
        c = {k: v.strip().strip("\"'`") for k, v in achados}
        if (c.get("modo") == "automatico" and c.get("status") == "aprovado" and c.get("aprovado_por") and c.get("aprovado_em")
                and re.match(r"\d{4}-\d\d-\d\d$", c.get("valido_ate", "")) and c["valido_ate"] >= date.today().isoformat()
                and do_funil(arq.parent, pedido)):
            return bloco.group(0)
    return ""


def liga(pedido):
    return any(n.endswith("status") and str(v).upper() in ("ACTIVE", "ENABLED", "ENABLE", "ON") for n, v in campos(pedido))


def mexe_no_anuncio(palavras, pedido):
    """Conector de anúncio que não é o da Meta: religar, mudar orçamento ou lance."""
    p = set(palavras)
    if "budget" in p and MUDA & p:
        return True
    if not ANUNCIO & p:
        return False
    return bool(RELIGA & p) or bool(MUDA & p) and (liga(pedido) or any(re.search("budget|bid", n) for n, _ in campos(pedido)))


def precisa_do_ok(ferramenta, pedido):
    if not ferramenta.startswith("mcp__"):
        return False
    nome = ferramenta.split("__")[-1]
    if nome.startswith("ads_"):
        if nome in ("ads_update_entity", "ads_activate_entity"):
            if nome == "ads_update_entity" and so_pausa(pedido):
                return False
            mandato = mandato_de_trafego(pedido)   # orçamento: as regras do Mandato cobrem; ligar: só com a regra R6 marcada nele
            if nome == "ads_activate_entity" or liga(pedido):
                return not re.search(r"^\s*[-*]\s*\[[xX]\]\s*\**R6\b", mandato, re.M)
            return not mandato
        if nome in ("ads_create_campaign", "ads_create_ad_set", "ads_create_ad"):
            return not nasce_pausado(pedido)
        if nome in ("ads_duplicate_entity", "ads_apply_recommendation"):
            return True
    if nome.startswith("ss_"):   # Talk Machine: cada envio já passa pela fila e pelas regras que o dono aprovou lá dentro
        return False
    palavras = [p for p in re.split(r"[_\-.]+", re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", nome).lower()) if p]
    if LEITURA & set(palavras[:2]) and palavras[0] not in AGE:   # "get_payment", "ads_get_…"
        return False
    if mexe_no_anuncio(palavras, pedido):
        return True
    if {"message", "messages"} & set(palavras) and CRIA & set(palavras):   # "messages_create" envia; "create_message_draft", não
        return "draft" not in palavras
    return bool(PEDE_OK & set(palavras))


def trava(entrada):
    if entrada.get("permission_mode") != "auto" or not precisa_do_ok(str(entrada.get("tool_name") or ""), entrada.get("tool_input") or {}):
        return ""
    return json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "permissionDecision": "ask",
        "permissionDecisionReason": "Isto gasta, publica ou envia em seu nome. O Agency Machine só faz com o seu ok."}}, ensure_ascii=False)


def main():
    try:
        sys.stdin.reconfigure(encoding="utf-8", errors="replace")
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        entrada = json.load(sys.stdin)
        texto = {"conversa": conversa, "trava": trava}[sys.argv[1]](entrada)
        if texto:
            print(texto)
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
