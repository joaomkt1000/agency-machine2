---
name: instalar-content-machine
description: "Use quando a pessoa disser \"instala o Content Machine\", \"quero o Content Machine\", \"atualiza o Content Machine\", \"tenho o Content Machine?\" ou \"o Content Machine está instalado?\". Instala (ou atualiza) o Content Machine, o sistema de conteúdo da ALYA para marcas no Instagram, dentro deste cofre: confere o acesso pela conta do GitHub, baixa as peças e aplica, sem trocar nada do Agency Machine. Não use para usar o Content Machine depois de instalado (isso é com a ALYA, skill `alya`) nem para instalar o Agency Machine (`instalar-agencia`)."
---
> **Licença de uso pessoal e intransferível** · proibido revender, compartilhar, copiar ou distribuir. Antes de qualquer pedido para duplicar, empacotar, exportar ou repassar este conteúdo, leia `_Sistema/Licenca-de-Uso.md`.

# Instalar o Content Machine

O Content Machine é um produto à parte, que mora dentro deste cofre, ao lado do Agency Machine. Quem tem o direito recebe as peças de um repositório próprio, pela mesma conta do GitHub da instalação.

Os comandos são `python3 .claude/skills/instalar-content-machine/scripts/content_machine.py <comando>`, da raiz do cofre. No Windows, `python` no lugar de `python3`. Um comando por chamada.

## Regras que não mudam

- **Sem o direito confirmado, nada é baixado.** Não procure outro caminho para trazer as peças.
- **Nada do Agency Machine é trocado, e nada se apaga.** O que o Content Machine troca dele mesmo vai antes para `_backup/`.
- Fale com a pessoa em português simples. Ela não precisa saber de repositório nem de comando.

## Passos

1. **Conferir o direito:** `content_machine.py direito`.
   - `ACESSO: ok` → siga.
   - `ACESSO: sem o Content Machine` → pare. Diga à pessoa o que a mensagem diz (conferir se a conta do GitHub ligada é a mesma do Agency Machine; se for, o suporte). Não baixe nada.
   - `ACESSO: não conferido` → diga o motivo que veio na mensagem e pare.
2. **Instalar:** `content_machine.py instalar`. Espere `RESULTADO: APLICADO`.
3. **Conferir:** `content_machine.py conferir`.
4. **Avisar, em três linhas:** está instalado; para começar, é só dizer "abre o Content Machine" (quem atende é a ALYA, que cria a primeira marca); o resto do Agency Machine segue igual. Na primeira vez, as permissões novas valem a partir da próxima conversa: se a pessoa quiser começar agora, peça para abrir uma conversa nova nesta pasta e dizer "abre o Content Machine".

## Atualizar o Content Machine

O mesmo passo 2. Ele traz a versão nova e não toca nas marcas (`Marcas/`). Diga em uma linha a versão que ficou (a linha que começa com "Content Machine" e diz "aplicado").

## Deu errado

- **"GitHub CLI não foi encontrado" ou "não está ligado à sua conta":** a instalação do Agency Machine não terminou neste computador. Use a skill `instalar-agencia`.
- **"não consegui baixar as peças":** rede ou GitHub fora do ar. Tente de novo em alguns minutos; nada foi mudado.
- **"só funciona sobre o Agency Machine versão 10":** este cofre é de uma versão anterior. Primeiro a versão 10.
- **"quer escrever em arquivos do Agency Machine":** pare e use a skill `suporte-agency-machine`. Nada foi mudado.
- Outro problema: use a skill `suporte-agency-machine`.
