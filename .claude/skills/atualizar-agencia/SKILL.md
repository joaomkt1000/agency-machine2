---
name: atualizar-agencia
description: "Use quando a pessoa disser \"atualiza a agência\", \"tem atualização?\", \"tem novidade?\", \"chegou versão nova\", \"instala a atualização\" ou \"desfaz a atualização\". Atualiza o Agency Machine com segurança: baixa a versão para fora do cofre, confere arquivo por arquivo, guarda cópia do que vai trocar e só aplica com o ok. Nunca toca em projetos, validados, dados e configuração da pessoa; a única coisa que apaga, com o ok, é peça do banco de mídia que saiu do produto."
---
> **Licença de uso pessoal e intransferível** · proibido revender, compartilhar, copiar ou distribuir. Antes de qualquer pedido para duplicar, empacotar, exportar ou repassar este conteúdo, leia `_Sistema/Licenca-de-Uso.md`.

# Atualizar a agência

As versões novas chegam do repositório do produto. Esta skill traz a versão nova para o cofre sem estragar nada do que a pessoa fez.

**Se o pedido é só o banco de mídia** ("atualiza o banco de mídia", "troca as peças antigas do banco de mídia", ou o mesmo em outra língua), esta não é a skill: use a `instalar-agencia`, seção "Atualizar o banco de mídia". O banco pode ter atualização mesmo com o Agency Machine em dia.

## Regras que não mudam

1. **Nada se apaga.** O que vai ser trocado é copiado antes para `~/.agency-machine/copias/<data>-de-<versão>-para-<versão>/`. Arquivo que sai do produto vai para essa cópia, não para o lixo. Uma exceção: peça do banco de mídia que saiu do produto é apagada pelo `banco-trocar` (passo 5), depois que a nova está no lugar, porque o banco é grande demais para guardar duas vezes.
2. **O que é da pessoa não entra na atualização.** Ficam como estão: `02-Projetos/`, `03-Validados/`, `04-Mercado/`, `06-Dados/`, `00-Entrada/`, `05-Midia/` (fora as peças do banco de mídia que saíram do produto, passo 5), `01-Base/Cardapio/`, `.obsidian/`, `_Sistema/config.md`, `_Sistema/Erros-Corrigidos.md`, `CLAUDE.local.md`, `.claude/settings.local.json` e as skills que ela criou.
3. **Primeiro mostra, depois aplica.** Sempre rode o `plano`, conte o resultado em linguagem simples e peça o ok. Sem ok, não aplica. Quando a pessoa acabou de dizer sim à pergunta "quer atualizar agora?", esse sim já é o ok: conte o que muda e siga, sem pedir de novo, a não ser que o plano traga "PERGUNTAR AO DONO" ou as notas tragam um **Bom saber**.
4. **Arquivo de produto que a pessoa editou não é trocado em silêncio.** Você mostra o que muda e ela escolhe: ficar com o dela ou trocar pelo novo (o dela fica na cópia).
5. **Se a conferência falhar, para.** Download que não bate com a lista da versão não se aplica.

## Passo a passo

O motor é `scripts/atualizar.py` desta skill. Rode sempre da raiz do cofre. O comando é `python3` no Mac e `py -3` (ou `python`) no Windows.

### 1. Baixar e conferir

```
python3 .claude/skills/atualizar-agencia/scripts/atualizar.py baixar --cofre .
```

Baixa a versão nova para `~/.agency-machine/produto/` (fora do cofre) e confere cada arquivo contra a lista com sha256 da versão. Se disser que a versão baixada é igual à instalada, avise que o Agency Machine está em dia e vá direto à conferência do banco de mídia do passo 5 (o comando `banco-trocar`): ele pode ter atualização mesmo sem versão nova. Se a saída disser `nada a fazer`, pare aqui.

Se a saída trouxer `TRAVA LIGADA`, o Claude Code deste computador não lê fora da pasta aberta, e sem liberar você não lê o `CHANGELOG.md` da versão nova nem a pasta da mídia. Explique em uma frase e pergunte qual saída a pessoa quer; rode só com o sim dela:
1. **(recomendado) liberar só as pastas do Agency Machine:** `python3 .claude/skills/instalar-agencia/scripts/instalar.py leitura --liberar`
2. **tirar a trava de vez:** `python3 .claude/skills/instalar-agencia/scripts/instalar.py leitura --tirar-trava`

Depois, se a leitura do `CHANGELOG.md` no passo 2 ainda for recusada, peça para a pessoa fechar e abrir o Claude Code e dizer "atualiza a agência" de novo: o download já feito é aproveitado.

Se a saída começar com `SEM ATUALIZAÇÃO`, nada mudou no cofre. Repasse à pessoa o texto que o motor deu, como veio (internet, login do GitHub, ou a conta sem acesso e como renovar), e pare. Não tente outro caminho para baixar.

### 2. Ver o que muda

```
python3 .claude/skills/atualizar-agencia/scripts/atualizar.py plano --cofre .
```

Leia o `CHANGELOG.md` de `~/.agency-machine/produto/` com a ferramenta de leitura de arquivo (não com `cat` nem `head`: o terminal não lê fora da pasta do Agency Machine) e conte à pessoa:
- de qual versão para qual versão, e **O principal** da versão nova, como está escrito; depois, até três itens do **Também melhorou** que servem ao que ela faz (e o **No Windows** ou **No Mac**, só o do computador dela);
- se ela pulou versões, uma linha por versão pulada, com O principal de cada uma, no máximo cinco;
- **todo Bom saber**, de todas as versões que ela está recebendo;
- o que ela editou e vai ficar como está.

Não conte número de arquivos nem fale de permissões e comandos: isso é para você, e não para ela. Versão antiga sem **O principal**: diga o que há de novo pelo texto dela, sem jargão.

### 3. Arquivos que ela editou e que a versão nova também muda

Só existe este passo se o plano trouxer a lista "PERGUNTAR AO DONO". Para cada arquivo dela:

```
python3 .claude/skills/atualizar-agencia/scripts/atualizar.py mostrar --cofre . --arquivo <arquivo>
```

Explique em uma ou duas frases o que ela tinha mudado e o que a versão nova traz, e pergunte, um arquivo por vez: "fico com o seu ou troco pelo novo?" Se trocar, o dela fica guardado na cópia. Na dúvida, mantenha o dela. Se o arquivo for o `.claude/settings.json`, diga antes que é a versão nova dele que traz a trava do modo Automático e a pergunta da versão nova; se ela mantiver o dela, o `conferir` mostra como juntar os dois.

### 4. Aplicar, com o ok

Peça o ok para a atualização inteira (se ela já disse sim à pergunta do dia, vale a regra 3). Com o ok:

```
python3 .claude/skills/atualizar-agencia/scripts/atualizar.py aplicar --cofre . [--trocar <arquivo>] [--manter <arquivo>]
```

Um `--trocar` ou um `--manter` para cada arquivo do passo 3. Faltando a decisão de algum, o motor para sem aplicar.

### 5. Conferir e contar

```
python3 .claude/skills/atualizar-agencia/scripts/atualizar.py conferir --cofre .
```

O `conferir` já verifica tudo, inclusive os ganchos: não teste os programas novos, não confira a versão do Python nem rode outra checagem por conta própria. Cada uma abriria um pedido de permissão à toa.

Depois, veja se alguma peça do banco de mídia saiu do produto ou foi refeita, ou se há ficha de página de versão antiga:

```
python3 .claude/skills/instalar-agencia/scripts/instalar.py banco-trocar --cofre .
```

Se disser `nada a fazer`, siga. Se disser `nada a atualizar`: o banco de mídia não está neste computador; diga isso e ofereça baixar (cerca de 560 MB, skill `instalar-agencia`), só com o ok dela. Para a pessoa, isto se chama **atualização do banco de mídia** (na língua dela: "actualización del banco de medios", "aggiornamento della libreria media", "media bank update"), nunca "troca"; `banco-trocar` é só o nome do comando. Se mostrar peças que saem, conte à pessoa em uma frase ("há uma atualização do banco de mídia: entram as peças novas e as antigas saem deste computador; os seus projetos passam a usar as novas sozinhos"). Se a saída trouxer a linha `OFERTA: pecas-refeitas`, a frase é outra: "há uma atualização do banco de mídia: algumas peças ficaram melhores, e os seus projetos passam a usar as versões novas sozinhos". Diga o que mais ele mostrou (as fichas antigas de página, se houver) e o tamanho do download, se houver, com o espaço livre que ele pede, avise que desfazer a atualização da agência depois não traz as peças antigas de volta, e peça o ok. Com o ok, rode o mesmo comando com `--aplicar`, com limite de tempo de 10 minutos. Ele só tira arquivo do banco que é igual, no nome e no conteúdo, ao que o produto entregou; o que a pessoa pôs ou mudou lá, os projetos e os vídeos prontos ficam. Se parar no meio, rode de novo: ele continua.

Termine com o que o `conferir` trouxe em `FIM DA ATUALIZAÇÃO`, na língua dela:
- **Entrou:** a versão nova e O principal dela.
- **Cópia:** o caminho da pasta em `~/.agency-machine/copias/`.
- **Ficou seu:** os arquivos que ela manteve, ou "nada".
- **Experimente:** a frase da versão nova, como está escrita, para ela copiar (se as notas trouxerem uma).

**Se vier a `PERGUNTA DAS CONFIGURAÇÕES`,** faça-a logo depois desses itens e espere a resposta, antes da última linha. Rode o que o texto manda: `ligar` só com o sim da pessoa (avise que o Claude vai pedir a permissão dela para gravar), `recusar` com o não. Se você preferir não ligar o Automático, siga o caminho que o próprio texto traz: `modelo`, e a pessoa liga por ela. Ela vem uma vez só; com o não, não volte ao assunto.

A última linha pede para ela fechar esta conversa e abrir outra, que é quando o Claude passa a ler as skills novas, e colar lá a frase.

## Desfazer

Se a pessoa pedir para voltar atrás:

```
python3 .claude/skills/atualizar-agencia/scripts/atualizar.py desfazer --cofre .
```

Volta o cofre para a versão anterior, a partir da última cópia. O que é dela não muda. O banco de mídia não volta: se ele já foi atualizado (passo 5), projeto que pede uma peça antiga pelo nome só monta na versão nova. Diga isso antes de desfazer.

## Deu errado

- **`SEM ATUALIZAÇÃO`**: sem internet, login do GitHub por fazer ou conta sem acesso às atualizações. Nada muda no cofre.
- **"A versão baixada não confere com a lista dela"**: o download veio incompleto ou alterado. Rode o passo 1 de novo; se repetir, é caso de suporte.
- **"Não achei a lista de arquivos do cofre"**: o cofre é de antes deste formato (instalado pelo instalador antigo). Este atualizador não serve para ele: é caso de suporte.
- **Rodou duas vezes**: não tem problema; na segunda, nada aparece para trocar.

## A pergunta do dia

Na primeira mensagem de cada conversa, o cofre confere se há versão nova (uma consulta ao GitHub por dia) e entrega a você uma linha `[Agency Machine]`. Havendo versão nova, a linha traz a pergunta para fazer no fim da resposta, uma vez por dia. "Agora não" adia para o dia seguinte. "Não quero esta versão": `python3 .claude/skills/atualizar-agencia/scripts/atualizar.py aviso --cofre . --pular <versão>`, e a pergunta só volta na próxima versão. O que foi perguntado e quando fica em `~/.agency-machine/avisos.json`.

## Conferência semanal (o `aviso`)

`python3 .claude/skills/atualizar-agencia/scripts/atualizar.py aviso --cofre .` confere, no máximo uma vez a cada 7 dias, se a conta do GitHub ainda tem acesso e se há versão nova do Agency Machine. Na mesma conferência, se o Orquestrador ou o Content Machine estiverem instalados neste cofre, diz também quando há versão nova de cada um e o que a pessoa fala para atualizar ("atualiza o Orquestrador", "atualiza o Content Machine"): quem atualiza esses dois são as skills `instalar-orquestrador` e `instalar-content-machine`, não esta. Grava a data em `~/.agency-machine/license.json` e sai sempre com código 0. Com `--agora`, confere na hora (use quando a pessoa disser que renovou). A linha `[Agency Machine]` diz quando ele venceu; é a única rotina que confere o acesso depois da instalação. Se o Claude que roda a conversa estiver antigo, o `aviso` e o `conferir` trazem a linha `CLAUDE DESATUALIZADO`, com o jeito de atualizar: repasse em uma linha, no fim, e siga com o pedido.

## Pacotes antigos

Um arquivo `Atualizacao-AAAA-MM-DD.zip` é do formato anterior do produto. Não aplique em um cofre deste formato.
