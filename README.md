# Bluesky Auto Cleaner

Apague automaticamente publicações antigas do Bluesky, sem instalar nada no computador. Projeto open source, em português, com GitHub Actions e sem dependências Python externas.

**Você controla o prazo e os tipos de conteúdo. O post fixado é sempre protegido. A limpeza começa desativada.**

## Comece aqui — sem programação

### 1. Faça sua cópia

Crie uma conta no GitHub, se ainda não tiver. No topo deste repositório, clique em **Use this template → Create a new repository**. Escolha um nome e clique em **Create repository**. Faça os próximos passos na **sua cópia**.

O projeto original é público. Sua cópia pode ser pública ou privada. Em repositórios públicos, os runners padrão do GitHub Actions são gratuitos; em privados, existem franquias e possíveis cobranças conforme seu plano. Não é necessário contratar servidor. [Entenda a cobrança oficial](https://docs.github.com/en/actions/concepts/billing-and-usage).

### 2. Experimente sem conectar sua conta

Abra **Actions → Limpeza do Bluesky → Run workflow**. Deixe **Usar dados fictícios** marcado e clique no botão verde **Run workflow**.

Abra a execução e o passo **Demonstrar com dados fictícios**. O resultado esperado é: **3 posts analisados; 1 antigo elegível; fixado e recente preservados**. Nada é conectado ou excluído. Essa demonstração usa prazo fixo de 30 dias; o campo de retenção só se aplica à simulação da sua conta.

### 3. Cadastre suas credenciais com segurança

No Bluesky, abra **Configurações → Privacidade e segurança → Senhas de aplicativo**, ou [abra a página de senhas de aplicativo](https://bsky.app/settings/app-passwords). Crie uma senha para este projeto, sem habilitar acesso a mensagens diretas. Use essa senha de aplicativo, nunca sua senha principal.

Na **sua cópia** do GitHub, abra **Settings → Secrets and variables → Actions → Secrets → New repository secret**. Cadastre:

| Nome exato | O que colocar |
| --- | --- |
| `BLUESKY_HANDLE` | Seu identificador completo, sem `@`, como `seunome.bsky.social` |
| `BLUESKY_APP_PASSWORD` | A senha de aplicativo criada no Bluesky |

Não escreva credenciais nos arquivos, nas variáveis públicas, nas issues ou nos campos de execução manual. Não envie suas credenciais ao autor deste projeto. Cada pessoa usa seus próprios Secrets, que não são copiados pelo template.

### 4. Escolha o que manter

Em **Settings → Secrets and variables → Actions → Variables → New repository variable**, crie apenas as opções que quiser alterar. Copie os nomes abaixo exatamente; `true` significa **sim** e `false` significa **não**.

| Variável | Padrão | Significado |
| --- | --- | --- |
| `RETENCAO_DIAS` | `30` | Manter conteúdos dos últimos N dias; inteiro de 1 a 36500 |
| `EXCLUIR_POSTS` | `true` | Excluir posts antigos, incluindo citações |
| `EXCLUIR_RESPOSTAS` | `false` | Também excluir respostas antigas, incluindo respostas em suas próprias threads |
| `EXCLUIR_REPOSTS` | `false` | Desfazer reposts antigos (não apaga a publicação de outra pessoa) |
| `LIMITE_EXCLUSOES` | `100` | Máximo de exclusões por execução, de 1 a 1000 |
| `LIMPEZA_ATIVA` | `false` | Somente `true` habilita exclusões diárias |

Exemplo: para manter 90 dias e limpar posts e reposts, crie `RETENCAO_DIAS = 90` e `EXCLUIR_REPOSTS = true`. Respostas continuarão preservadas.

A proteção do fixado é obrigatória e não precisa de configuração. Curtidas, mensagens diretas, seguidores, listas e favoritos não são alterados. Um post salvo nos favoritos ou curtido por você **não** recebe proteção extra: apenas o fixado é protegido.

### 5. Simule sua conta antes de ativar

Volte a **Actions → Limpeza do Bluesky → Run workflow**. **Desmarque Usar dados fictícios.** Deixe o prazo vazio para usar a configuração permanente ou informe outro número apenas para esse teste.

Abra a execução e consulte o resumo:

- `analisados`: registros examinados nas categorias selecionadas;
- `posts`, `respostas`, `reposts`: quantidades elegíveis por categoria;
- `elegiveis`: total antigo que passou pelos filtros;
- `nesta_execucao`: quantidade selecionada após aplicar o limite;
- `excluidos`: aparece somente quando há exclusões reais.

**Execuções manuais são sempre simulações**, mesmo que `LIMPEZA_ATIVA` esteja habilitada. Os logs não exibem textos, links de posts, identificadores da conta ou credenciais. Em repositórios públicos, as contagens e o histórico de execução são públicos.

Se a simulação falhar, veja a seção de problemas abaixo. Confira as contagens e ajuste o prazo antes de continuar.

### 6. Ative a limpeza diária

Depois de conferir a simulação, defina a variável **`LIMPEZA_ATIVA` como `true`**. Isso autoriza exclusões permanentes de acordo com suas regras. Não há lixeira nem recuperação automática; exporte seus dados pelo Bluesky antes de ativar se quiser uma cópia.

O agendamento está configurado para **06:17 UTC**, equivalente a **03:17 em São Paulo (UTC−3)**. O computador pode ficar desligado. O GitHub pode atrasar ou deixar de executar agendamentos; não é uma garantia de exclusão em horário exato. [Regras oficiais de agendamento](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule).

Se houver mais registros elegíveis que o limite, eles serão processados gradualmente em dias posteriores. A ordem segue as chaves dos registros da API, sem garantia de excluir primeiro os mais antigos.

**Atenção à continuidade:** o GitHub desativa agendamentos em repositórios públicos após 60 dias sem atividade no repositório. Verifique a aba Actions periodicamente e reative o workflow quando necessário. Não há commits artificiais para contornar essa regra. Em forks, agendamentos também começam desabilitados; prefira **Use this template**. [Como reativar](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/disable-and-enable-workflows).

## Como parar

Defina `LIMPEZA_ATIVA = false`. Para interromper uma execução já iniciada, abra-a em Actions e use **Cancel workflow**; o que já foi excluído não pode ser desfeito. Também é possível revogar a senha de aplicativo no Bluesky e usar **Disable workflow** no menu do workflow.

## Problemas comuns

| Situação | O que fazer |
| --- | --- |
| “Cadastre BLUESKY_HANDLE…” | Crie os dois Secrets na sua cópia, com os nomes exatos |
| HTTP 401 ou falha ao entrar | Confira o identificador e substitua o Secret por uma senha de aplicativo válida |
| HTTP 429 ou limite da API | Espere e tente uma simulação mais tarde; não dispare várias execuções seguidas |
| HTTP 400 durante exclusão | Pode ser conflito de versão: um post ou o perfil mudou enquanto a limpeza rodava. Execute uma simulação; a próxima limpeza reavaliará os registros |
| Falha de perfil ou paginação | A ferramenta para por segurança. Tente depois; não desative a proteção |
| Execução diária aparece como ignorada | Verifique se `LIMPEZA_ATIVA` está exatamente `true` e se há Secrets |
| Workflow não aparece | Confirme que está na sua cópia, na aba Actions, e habilite Actions se o GitHub pedir |
| Nada é elegível | Confira o prazo, as categorias selecionadas e se o único post antigo é o fixado |
| Parou após semanas | Verifique a regra de 60 dias e reative o workflow |
| Erro inesperado | Rode o workflow Testes; relate apenas a mensagem genérica e a versão do projeto, sem dados pessoais |

Para contas hospedadas em outro provedor, configure a variável opcional `BLUESKY_SERVICE` com a origem HTTPS do seu **PDS confiável**, por exemplo `https://pds.exemplo.org`, sem caminho. Sua senha de aplicativo será enviada a esse servidor. O padrão é `https://bsky.social`. Após entrar, o projeto usa o PDS informado no documento da sessão.

## Como funciona e limites

- Python 3.12+, somente biblioteca padrão. Nenhuma instalação de pacotes é necessária.
- Lê registros próprios com `com.atproto.repo.listRecords`, com cursor e páginas de até 100. Não pressupõe ordenação cronológica e não para ao encontrar um post recente.
- Lê todas as páginas selecionadas antes de excluir; se a leitura falhar, não inicia exclusões. Contas grandes podem atingir o limite de 20 minutos do job.
- Usa `createdAt` do próprio registro: no repost, é a data do repost, não a do post original. Datas inválidas ou sem fuso são preservadas; o limite de idade é estrito (`idade > N dias`).
- Consulta o fixado diretamente no perfil do PDS. Erros impedem exclusão; somente `RecordNotFound` significa perfil ausente.
- Revalida o fixado antes de cada exclusão e envia `swapRecord` e `swapCommit`: uma alteração concorrente no registro ou repositório impede a escrita. Isso também pode interromper a limpeza se você estiver publicando durante a execução.
- Repetições limitadas para leituras com HTTP 429/5xx, timeout de rede, intervalo entre exclusões e uma execução por vez. Escritas não são repetidas automaticamente após falha ambígua.
- Se uma falha ocorrer após algumas exclusões, as anteriores permanecem realizadas. A próxima execução calcula tudo novamente; não há rollback.
- A exclusão ocorre no PDS. Outros serviços, caches e cópias de terceiros podem continuar exibindo conteúdo; não é uma garantia de apagamento de toda a internet.
- Tokens ficam em memória. Não há telemetria, banco de dados, arquivos de credenciais ou publicação de conteúdo nos logs. Somente o passo de limpeza recebe os Secrets; testes de pull requests não os recebem.

Referências de API: [listRecords](https://github.com/bluesky-social/atproto/blob/main/lexicons/com/atproto/repo/listRecords.json), [deleteRecord e controles de versão](https://github.com/bluesky-social/atproto/blob/main/lexicons/com/atproto/repo/deleteRecord.json), [perfil e pinnedPost](https://github.com/bluesky-social/atproto/blob/main/lexicons/app/bsky/actor/profile.json).

## Para contribuir ou executar localmente

```sh
python -m unittest discover -s tests -v
python demo.py
python cleaner.py --help
```

Para simular sua conta localmente, configure as variáveis no seu ambiente de forma privada e execute `python cleaner.py`. O programa **não carrega arquivos .env**. A execução real exige `python cleaner.py --execute` e `LIMPEZA_ATIVA=true`.

Os testes usam apenas dados fictícios e cobrem retenção, fusos, tipos, fixado, paginação, limites, falhas, proteção de conta, controles de versão e simulação. CI executa em Python 3.12 e 3.13. Verificações automatizadas não substituem uma simulação autenticada na sua própria conta.

Contribuições pequenas e testes de comportamento são bem-vindos. Não inclua credenciais ou conteúdo de contas em issues, fixtures ou pull requests. Ao copiar via template, atualizações futuras do original não são aplicadas automaticamente; revise e incorpore as mudanças desejadas.

## Licença

MIT — consulte [LICENSE](LICENSE). Projeto independente, sem vínculo oficial com Bluesky ou GitHub.
