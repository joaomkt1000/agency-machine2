"""Troca, no banco de mídia já instalado, as peças que saíram do produto pelas que entraram no lugar.
Quem chama é o instalar.py (comando banco-trocar). Só biblioteca padrão.

A lista vem do produto: .claude/skills/estudio-video/base/pecas-trocadas.json (peça antiga, tamanho, sha256 e a nova).
Peça refeita com o mesmo nome: a lista traz, em "antes", o sha256 de cada versão que já entregamos. Só quem é igual a uma delas é trocada; a que a pessoa mudou fica.
Ordem, sempre: 1) põe as peças novas que faltam, conferidas pelo sha256 do pacote; 2) junta os catálogos; 3) confere;
4) só então apaga a peça antiga, e só se o nome E o sha256 dela são os da lista e a nova, no disco, é igual à da lista. Arquivo que a pessoa pôs ou mudou fica
onde está, com o item dele no catálogo. Nada fora das pastas Banco-Estudio e Banco-Premium é lido nem tocado: vídeo
pronto, projeto e o que ela gravou não entram aqui. No cofre, só as fichas de página das versões 6 e 7 (referencias-antigas.json), pela mesma regra. Cópia dos catálogos de antes em ~/.agency-machine/copias/.
Pode rodar de novo: continua de onde parou."""
import hashlib
import json
import os
import shutil
import stat
import zipfile
from pathlib import Path

DOCUMENTOS = ("CREDITOS.md", "VERSAO.txt", "ORIGEM.md")
PAPEL_QUE_SAIU = ("licencas/agregadores/sons-cc0-motion-pro-CREDITOS.md", "8006a8861d5a47882237171228dfab535ee1043556565cc6a72b44595168d999")
MANIFESTO = "_manifesto.jsonl"
DO_SISTEMA = (".DS_Store", "Thumbs.db", "desktop.ini")


def documento(rel):
    """Papel do banco que acompanha a versão: créditos, recibos de licença e a nota dos códigos de terceiros."""
    return rel in DOCUMENTOS or rel.startswith("licencas/") or rel == "codigo/video-use-mit/EQUIVALENTES.md"


def sha(caminho):
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def ler_trocas(cofre):
    """(peças que saem, peças novas do produto). Sem a lista, vazios."""
    arq = Path(cofre) / ".claude/skills/estudio-video/base/pecas-trocadas.json"
    try:
        d = json.loads(arq.read_text(encoding="utf-8"))
        return d["trocas"], d["novas"]
    except (OSError, ValueError, KeyError):
        return {}, {}


def igual(arq, ficha):
    """O arquivo no disco é, byte a byte, o da lista?"""
    return arq.is_file() and arq.stat().st_size == ficha["bytes"] and sha(arq) == ficha["sha256"]


def refeita(arq, ficha):
    """O arquivo no disco é uma versão anterior nossa desta mesma peça?"""
    return any(igual(arq, v) for v in ficha.get("antes", ()))


def nossa(arq, t):
    """O arquivo no disco é a peça antiga como nós a entregamos, em qualquer versão dela?"""
    return igual(arq, t) or refeita(arq, t)


def onde(alvos, chave):
    """"Banco-X/pasta/arquivo" -> caminho no computador, ou None se não é de um banco conhecido ou sai da pasta dele."""
    banco, _, rel = chave.partition("/")
    partes = rel.split("/")
    if banco not in alvos or "\\" in rel or ":" in rel or any(p in ("", ".", "..") for p in partes):
        return None
    return alvos[banco].joinpath(*partes)


def plano(alvos, trocas, novas):
    """O que há a fazer neste computador, sem mudar nada."""
    listadas, recibos = catalogadas(alvos), _recibos(alvos)
    p = {"sai": [], "faltam": set(), "mudadas": [], "orfas": [], "ocupadas": set(), "refeitas": set(), "papeis": set()}
    substitutas = {t["novo"] for t in trocas.values()}
    for n in substitutas | {n for n, f in novas.items() if f.get("antes")}:
        arq = onde(alvos, n)
        if not arq:
            continue
        if not arq.exists():
            if n in substitutas:
                p["faltam"].add(n)
        elif not igual(arq, novas[n]):
            if refeita(arq, novas[n]):
                p["refeitas"].add(n)
            else:
                p["ocupadas"].add(n)                   # cortada no meio de uma cópia, ou arquivo da pessoa com esse nome
        elif n not in listadas:
            if n in substitutas:
                p["faltam"].add(n)
        elif _recibo_velho(recibos, novas, n):         # a peça já entrou e a rodada parou antes dos papéis
            p["papeis"].add(n)
    for antiga, t in trocas.items():
        a = onde(alvos, antiga)
        if not a:
            continue
        if a.is_file():
            p["sai" if nossa(a, t) else "mudadas"].append(antiga)
        elif antiga in listadas:
            p["orfas"].append(antiga)
    p["presas"] = [k for k in p["sai"] if trocas[k]["novo"] in p["ocupadas"]]
    minhas = {n for n in p["ocupadas"] if novas[n].get("antes")} - {trocas[k]["novo"] for k in p["presas"]}
    p["ocupadas"] -= minhas                            # peça refeita que a pessoa mudou, e nenhuma antiga espera por ela: fica, sem travar a troca
    p["mudadas"] += sorted(minhas)
    return p


def catalogos(pasta):
    return sorted((pasta / "catalogo").glob("*.json")) if (pasta / "catalogo").is_dir() else []


def _ler(arq):
    return json.loads(arq.read_text(encoding="utf-8-sig"))


def _soltar(arq):
    """Windows: arquivo marcado como somente leitura não se troca nem se apaga."""
    os.chmod(arq, stat.S_IWRITE | stat.S_IREAD)


def _por(parte, arq):
    try:
        os.replace(parte, arq)
    except PermissionError:
        if not arq.is_file():
            raise
        _soltar(arq)
        os.replace(parte, arq)


def _apagar(arq):
    try:
        arq.unlink()
    except PermissionError:
        _soltar(arq)
        arq.unlink()


def _gravar(arq, texto):
    parte = arq.with_name(arq.name + ".parte")
    parte.write_bytes(texto.encode("utf-8"))
    _por(parte, arq)


def _itens(d):
    return d.get("itens") if isinstance(d, dict) and isinstance(d.get("itens"), list) else None


def catalogadas(alvos):
    """{"Banco-X/arquivo"} de tudo que os catálogos instalados listam."""
    return {f"{b}/{i.get('arquivo')}" for b, pasta in alvos.items() for c in catalogos(pasta) for i in _itens(_ler(c)) or []}


def _recibos(alvos):
    """{"Banco-X/arquivo": sha256} dos recibos do banco instalado."""
    r = {}
    for b, pasta in alvos.items():
        m = pasta / MANIFESTO
        for l in m.read_text(encoding="utf-8").splitlines() if m.is_file() else []:
            if l.strip():
                d = json.loads(l)
                r[f"{b}/{d.get('arquivo')}"] = d.get("sha256")
    return r


def _recibo_velho(recibos, novas, n):
    return recibos.get(n) in {v["sha256"] for v in novas[n].get("antes", ())}


def faltando(alvos, novas, nunca_vieram=False):
    """Peças novas que não estão no computador; com nunca_vieram, só as que também não têm recibo (a pessoa não as tirou)."""
    recibos = _recibos(alvos) if nunca_vieram else {}
    return {n for n in novas if onde(alvos, n) and not onde(alvos, n).exists() and n not in recibos}


def sem_papel(alvos, novas):
    """Peças novas que já estão no computador, iguais às da lista, e ainda fora do catálogo ou dos recibos: a rodada parou antes de acabar os papéis."""
    listadas, recibos = catalogadas(alvos), _recibos(alvos)
    return {n for n, f in novas.items() if (n not in listadas or n not in recibos) and onde(alvos, n) and igual(onde(alvos, n), f)}


class Avulsas:
    """Os papéis do pacote (um zip pequeno) e as peças baixadas uma a uma, lidos como se fossem o pacote inteiro."""
    def __init__(self, papeis, pecas):
        self.zip, self.pecas = zipfile.ZipFile(papeis), pecas          # {"Banco-X/arquivo": onde a peça baixada está}

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.zip.close()

    def namelist(self):
        return [*self.zip.namelist(), *self.pecas]

    def open(self, nome):
        return open(self.pecas[nome], "rb") if nome in self.pecas else self.zip.open(nome)

    def read(self, nome):
        with self.open(nome) as f:
            return f.read()


def _em_dia(item, atual):
    """O item do catálogo com o texto desta versão. O link é do autor da peça: se a atual não tem, o da anterior sai."""
    return {**{k: v for k, v in item.items() if k != "link" or "link" in atual}, **atual}


def _guardar(guarda, pasta, arq):
    destino = guarda / pasta.name / arq.relative_to(pasta)
    if not destino.exists():
        destino.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(arq, destino)


def por_novas(alvos, novas, zip_, guarda, diz, todas=None):
    """Extrai do pacote (o zip inteiro, ou as Avulsas) as peças novas do produto que faltam (cada uma conferida), põe a versão atual no lugar da peça refeita
    que ainda é a nossa, e leva os itens e os recibos delas aos catálogos. O recibo é o último: é por ele que a rodada seguinte
    sabe o que faltou. Peça de `todas` que já está no disco, igual à desta versão, só tem o texto do catálogo posto em dia. O que a pessoa tirou do banco e não é peça nova não volta. Devolve as falhas."""
    falhas, postas, refeitas = [], 0, set()
    with zip_ if isinstance(zip_, Avulsas) else zipfile.ZipFile(zip_) as z:
        nomes = set(z.namelist())
        lista = [json.loads(l) for l in z.read("_manifesto-versao.jsonl").decode("utf-8").splitlines() if l.strip()]
        parcial = any(not onde(alvos, c).exists() for c in (f"{l['banco']}/{l['arquivo']}" for l in lista if not documento(l["arquivo"]) and l["arquivo"] != MANIFESTO and not l["arquivo"].startswith("catalogo/")) if c not in novas and onde(alvos, c))
        for l in lista:
            chave, rel = f"{l['banco']}/{l['arquivo']}", l["arquivo"]
            alvo = onde(alvos, chave)
            if not alvo or chave not in nomes or not alvos[l["banco"]].is_dir():
                continue
            if chave not in novas and not documento(rel) or rel == "VERSAO.txt" and parcial:   # o VERSAO.txt conta as peças do pacote inteiro
                continue
            if chave in novas and l["sha256"] != novas[chave]["sha256"]:
                falhas.append(f"{chave} no pacote não é a peça desta versão")
                continue
            if documento(rel):
                if alvo.is_file() and sha(alvo) != l["sha256"]:
                    _guardar(guarda, alvos[l["banco"]], alvo)
                elif alvo.is_file():
                    continue
            elif alvo.exists() and not refeita(alvo, novas[chave]):   # já instalada, ou arquivo da pessoa com esse nome: não toca
                continue
            era = alvo.exists() and chave in novas
            alvo.parent.mkdir(parents=True, exist_ok=True)
            parte = alvo.with_name(alvo.name + ".parte")
            with z.open(chave) as origem, open(parte, "wb") as saida:
                shutil.copyfileobj(origem, saida, 1 << 20)
            if sha(parte) != l["sha256"]:
                parte.unlink()
                falhas.append(f"{chave} veio diferente do esperado")
                continue
            if era:
                try:
                    _por(parte, alvo)
                    refeitas.add(chave)
                except OSError:                        # em uso: a próxima rodada termina
                    parte.unlink()
                continue
            _por(parte, alvo)
            postas += chave in novas
        for pasta in alvos.values():
            saiu = pasta.joinpath(*PAPEL_QUE_SAIU[0].split("/"))
            if saiu.is_file() and sha(saiu) == PAPEL_QUE_SAIU[1]:
                _guardar(guarda, pasta, saiu)
                _apagar(saiu)
        recibos = _recibos(alvos)
        refeitas |= {n for n, f in novas.items() if onde(alvos, n) and _recibo_velho(recibos, novas, n) and igual(onde(alvos, n), f)}
        for banco, pasta in alvos.items():
            if not pasta.is_dir():
                continue
            for nome in sorted(n for n in nomes if n.startswith(f"{banco}/catalogo/") and n.endswith(".json")):
                novo, arq = json.loads(z.read(nome).decode("utf-8")), pasta / "catalogo" / nome.rsplit("/", 1)[1]
                if _itens(novo) is None:
                    if not arq.exists():
                        arq.parent.mkdir(parents=True, exist_ok=True)
                        _gravar(arq, z.read(nome).decode("utf-8"))
                    continue
                velho = _ler(arq) if arq.is_file() else {**novo, "itens": []}
                tem = {i.get("arquivo") for i in velho["itens"]}
                entram = [i for i in novo["itens"] if i["arquivo"] not in tem and f"{banco}/{i['arquivo']}" in novas and igual(pasta / i["arquivo"], novas[f"{banco}/{i['arquivo']}"])]
                atuais = {i["arquivo"]: i for i in novo["itens"] if f"{banco}/{i['arquivo']}" in refeitas or (f := (todas or novas).get(f"{banco}/{i['arquivo']}")) and igual(pasta / i["arquivo"], f)}
                mudou = [i for i in velho["itens"] if i.get("arquivo") in atuais and _em_dia(i, atuais[i["arquivo"]]) != i]
                if entram or mudou:
                    if arq.is_file():
                        _guardar(guarda, pasta, arq)
                    for i in mudou:
                        certo = _em_dia(i, atuais[i["arquivo"]])
                        i.clear()
                        i.update(certo)
                    velho["itens"] += entram
                    arq.parent.mkdir(parents=True, exist_ok=True)
                    _gravar(arq, json.dumps(velho, ensure_ascii=False, indent=1) + "\n")
            if f"{banco}/{MANIFESTO}" in nomes:
                arq = pasta / MANIFESTO
                linhas = arq.read_text(encoding="utf-8").splitlines() if arq.is_file() else []
                linhas = [l for l in linhas if l.strip() and f"{banco}/{json.loads(l).get('arquivo')}" not in refeitas]
                tem = {json.loads(l).get("arquivo") for l in linhas}
                do_pacote = {(json.loads(l)["arquivo"], json.loads(l).get("sha256")): l for l in z.read(f"{banco}/{MANIFESTO}").decode("utf-8").splitlines() if l.strip()}
                entram = [l for (a, _), l in do_pacote.items() if a not in tem and (f"{banco}/{a}" in novas or documento(a))]
                antes = linhas                         # mesmo arquivo, mesmo sha256: vale o texto do recibo desta versão
                papeis = {a: l for (a, _), l in do_pacote.items() if documento(a)}     # o papel já foi trocado pelo desta versão: o recibo dele também
                linhas = [papeis.get(json.loads(l).get("arquivo")) or do_pacote.get((json.loads(l).get("arquivo"), json.loads(l).get("sha256")), l) for l in linhas]
                if entram or linhas != antes:
                    if arq.is_file():
                        _guardar(guarda, pasta, arq)
                    _gravar(arq, "\n".join(linhas + entram) + "\n")
    diz(f"  ok     {postas} peça(s) nova(s) no banco")
    if refeitas:
        diz(f"  ok     {len(refeitas)} peça(s) refeita(s) na versão atual")
    return falhas


def _limpar_vazias(pastas, limites):
    """Tira cada pasta que ficou vazia, subindo até o limite."""
    for p in sorted(pastas, key=lambda x: -len(x.parts)):
        try:
            while p not in limites and p.is_dir() and not any(x.name not in DO_SISTEMA for x in p.iterdir()):
                for x in p.iterdir():
                    x.unlink()
                p.rmdir()
                p = p.parent
        except OSError:
            pass                                       # pasta em uso: vazia, não atrapalha


def tirar_antigas(alvos, trocas, novas, guarda, diz):
    """Apaga cada peça antiga que é mesmo a nossa e cuja nova já está no lugar. O catálogo é limpo ANTES de apagar: se parar no meio,
    nenhum catálogo fica citando peça que não existe mais (o projeto antigo já recebe a nova pelo nome)."""
    presas, foram, sem_nova, saem = [], [], [], []
    pastas, listadas, saiu = set(), catalogadas(alvos), 0
    certas = {n for n in {t["novo"] for t in trocas.values()} if n in listadas and onde(alvos, n) and igual(onde(alvos, n), novas[n])}
    for antiga, t in trocas.items():
        a, n = onde(alvos, antiga), onde(alvos, t["novo"])
        if not a or not n:
            continue
        if not a.is_file():
            foram.append(antiga)                       # já tinha saído: só limpa o catálogo
            continue
        if not nossa(a, t):
            continue                                   # mesmo nome, outro conteúdo: é da pessoa
        if t["novo"] not in certas:                    # a nova tem de estar no disco, igual à da lista, e no catálogo
            sem_nova.append(antiga)
            continue
        foram.append(antiga)
        saem.append(antiga)
    for banco, pasta in alvos.items():
        fora = {c.partition("/")[2] for c in foram if c.startswith(banco + "/")}
        if not fora or not pasta.is_dir():
            continue
        for c in catalogos(pasta):
            d = _ler(c)
            its = _itens(d)
            if its and any(i.get("arquivo") in fora for i in its):
                _guardar(guarda, pasta, c)
                d["itens"] = [i for i in its if i.get("arquivo") not in fora]
                _gravar(c, json.dumps(d, ensure_ascii=False, indent=1) + "\n")
        m = pasta / MANIFESTO
        if m.is_file():
            linhas = [l for l in m.read_text(encoding="utf-8").splitlines() if l.strip()]
            fica = [l for l in linhas if json.loads(l).get("arquivo") not in fora]
            if len(fica) != len(linhas):
                _guardar(guarda, pasta, m)
                _gravar(m, "\n".join(fica) + "\n")
    for antiga in saem:
        a = onde(alvos, antiga)
        try:
            _apagar(a)
            saiu += 1
            pastas.add(a.parent)
        except OSError:
            presas.append(antiga)                      # em uso: a próxima rodada termina
    _limpar_vazias(pastas, set(alvos.values()))
    diz(f"  ok     {saiu} peça(s) antiga(s) fora do banco")
    return presas, sem_nova


def _sha_sem_cr(arq):
    """O sha256 do texto com a quebra de linha do produto: no Windows, o mesmo texto pode ter sido gravado com \\r\\n."""
    return hashlib.sha256(arq.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def referencias(cofre):
    """Fichas de página das versões 6 e 7 que ainda estão no cofre, iguais, no nome e no sha256, às que o produto entregou.
    Saíram do produto (as skills de página usam o kit próprio). Ficha mudada ou criada pela pessoa não entra."""
    try:
        d = json.loads((Path(__file__).resolve().parent / "referencias-antigas.json").read_text(encoding="utf-8"))
        pasta, fichas = Path(cofre).joinpath(*d["pasta"].split("/")), d["arquivos"]
    except (OSError, ValueError, KeyError):
        return []
    if not pasta.is_dir():
        return []
    return [a for a, s in ((pasta.joinpath(*rel.split("/")), s) for rel, s in fichas.items()) if a.is_file() and s in (sha(a), _sha_sem_cr(a))]


def tirar_referencias(cofre, diz):
    """Apaga as fichas antigas do produto e as pastas que ficarem vazias. Devolve quantas não saíram."""
    fichas, presas, pastas = referencias(cofre), 0, set()
    topo = Path(cofre) / "01-Base" / "Paginas"
    for a in fichas:
        try:
            _apagar(a)
            pastas.add(a.parent)
        except OSError:
            presas += 1
    _limpar_vazias(pastas, {topo})
    diz(f"  ok     {len(fichas) - presas} ficha(s) antiga(s) de página fora do cofre")
    return presas


def _papeis(pasta):
    return {pasta / d for d in DOCUMENTOS} | {pasta / MANIFESTO} | set(catalogos(pasta))


def vazio(pasta):
    """Pasta de banco que só tem os papéis (catálogos sem item nenhum, recibos e textos)."""
    papeis = _papeis(pasta)
    return pasta.is_dir() and not any(x.is_file() and x not in papeis and x.name not in DO_SISTEMA for x in pasta.rglob("*")) \
        and not any(_itens(_ler(c)) for c in catalogos(pasta))


def aposentar_vazio(pasta, guarda):
    """Banco-Premium sem nenhuma peça (só os papéis dele): vai para a cópia. Com qualquer outro arquivo, fica."""
    if not vazio(pasta):
        return False
    papeis = _papeis(pasta)
    for x in [x for x in pasta.rglob("*") if x.is_file()]:
        if x in papeis:
            _guardar(guarda, pasta, x)
        _apagar(x)
    for x in sorted((x for x in pasta.rglob("*") if x.is_dir()), key=lambda y: -len(y.parts)):
        x.rmdir()
    pasta.rmdir()                                      # em uso: sobe o aviso, e a próxima rodada termina
    return True
