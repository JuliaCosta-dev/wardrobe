# Fase 12 — Testes e Qualidade

**Área:** Backend
**Data da auditoria inicial:** 05/12/2026
**Branch de trabalho:** `feature/backend-quality-hardening`
**Base:** `develop` em `15663c0`
**Status:** Auditoria inicial registrada; a etapa de cobertura estendida e seus
resultados atuais estão em [`docs/testing/phase12-coverage-hardening.md`](../testing/phase12-coverage-hardening.md).

As seções 1.2–1.6 registram a situação encontrada antes das alterações. A seção
1.5 também foi complementada com o incidente descoberto ao ativar migrations.

## 1. Auditoria inicial

### 1.1. Escopo e método

Foram inspecionados os módulos do backend, testes, dependências, configurações,
workflow de CI, documentação de infraestrutura e ambiente, migrations e estado
dos bancos configurados. Nenhum dado de usuário foi consultado.

O worktree já estava na branch solicitada, alinhada ao commit de `develop`.
Os arquivos não rastreados `backend/.coverage` e `backend/coverage.xml`
existiam antes desta execução e foram preservados.

### 1.2. Testes existentes e lacunas

O Pytest coletou **148 testes** em 15 módulos com testes. Existem 17 arquivos
`test_*.py`; `test_hairstyles.py` e `test_met_no_client.py` estão vazios.

Há testes de integração HTTP e persistência para autenticação básica, perfis,
peças, imagens, looks, favoritos, utilizações e feedback. Também há testes
unitários para partes dos algoritmos de recomendação, análise de imagem,
recomendação de maquiagem e extração de previsão meteorológica.

Lacunas observadas:

- Não há testes executáveis do cliente MET Norway nem dos endpoints de
  recomendações de penteados.
- As recomendações de looks têm testes de autenticação/validação, mas não um
  fluxo de sucesso HTTP cobrindo serviço, persistência e resposta.
- A autenticação não cobre casos como token inválido/expirado/tipo incorreto,
  usuário inativo, login bem-sucedido e expiração/reuso concorrente de refresh.
- A cobertura de autorização e isolamento varia por recurso; os casos
  existentes não demonstram isolamento para todos os endpoints de escrita.
- Não há validação automatizada de constraints e cascatas do banco nem aplicação
  das migrations no banco de testes.
- Parte dos testes de serviços usa doubles para isolar lógica, mas isso não
  substitui testes reais dos fluxos HTTP, persistência e integração externa.

### 1.3. Cobertura inicial

O XML preexistente registra **1.354 de 3.180 linhas cobertas (42,58%)**.
Esse número é referência do artefato encontrado, não uma execução de baseline
reproduzida nesta auditoria. Branch coverage não estava habilitada
(0 branches medidas).

Resumo por camada no relatório encontrado:

| Camada | Cobertura de linhas |
|---|---:|
| API v1 | 42,14% |
| Repositórios | 29,87% |
| Serviços | 20,04% |
| Schemas | 87,93% |
| Models | 99,68% |

As maiores lacunas estão nos serviços, repositórios e fluxos HTTP de endpoints.
O alto valor dos models mede principalmente sua importação; não demonstra, por
si só, integridade de constraints no PostgreSQL.

### 1.4. Isolamento, autenticação e integridade

- Na configuração original, `tests/conftest.py` chamava
  `Base.metadata.drop_all/create_all` para a suíte.
  Isso não testa a cadeia Alembic e não tem uma guarda explícita contra a URL
  do banco principal.
- A configuração observada distingue o banco de testes do banco da aplicação.
  O banco de testes estava vazio e sem `alembic_version`; nenhum conteúdo de
  usuário foi lido.
- Na configuração original, `test_main.py` instanciava `TestClient` diretamente. O health check usa o
  `engine` normal da aplicação, não a conexão do banco de testes.
- O isolamento do armazenamento de imagens está apenas em
  `test_garment_images.py`; testes de imagens em outros módulos podem escrever
  em `backend/storage/garments`.
- A maioria das rotas de recursos depende de usuário/perfil autenticado; já
  existem cenários de acesso cruzado para peças, imagens, looks e feedback.
  A matriz precisa ser completada para operações de escrita e tokens.
- Os payloads de teste observados são sintéticos; as imagens são geradas pelo
  próprio teste. Nenhum segredo foi incluído nesta auditoria.

### 1.5. Dependências, configuração, migrations e CI

- `backend/pyproject.toml` inicialmente declarava pytest, HTTPX e Ruff no extra
  `dev`, mas não declarava `pytest-cov` nem opções de cobertura.
- `pytest-cov` está instalado no ambiente virtual local, mas essa instalação
  não torna a dependência reproduzível em CI.
- Não foi encontrado `pydantic.toml` na raiz nem em `backend/`; nenhum arquivo
  Pydantic foi alterado.
- A cadeia original contém 14 revisões, uma raiz e uma única cabeça
  (`f5b8b2cfef58`).
  `alembic check` no banco principal configurado concluiu com
  `No new upgrade operations detected`. A checagem não era confiável: a
  inspeção posterior encontrou `OutfitUsage` ausente de
  `app.models.__init__`, então a metadata carregada diretamente pelo ambiente
  Alembic não incluía esse model nem podia detectar a ausência de sua tabela.
  Isso tampouco valida migrations no banco de testes.
- A cadeia contém uma divergência: a revisão
  `d30d782fe0d7` remove `outfit_usages`, sem revisão posterior que a
  recrie, embora o model e os endpoints atuais ainda dependam da tabela.
  A checagem inicial não detectava a lacuna porque o model não fazia parte da
  metadata carregada pelo Alembic.
- `migrations/env.py` sobrescrevia qualquer URL Alembic recebida e sempre
  apontava para `DATABASE_URL`. A primeira execução da fixture pretendia
  migrar o banco de testes, mas executou `upgrade head` no banco da aplicação;
  o `check` subsequente encontrou a tabela `outfit_usages` removida pela
  revisão acima. Uma revisão aditiva foi criada e a execução seguinte aplicou
  a cadeia também no banco da aplicação, recriando a tabela se ausente.
  Se existiam registros nessa tabela, eles podem ter sido perdidos. Nenhum
  registro foi consultado; operações adicionais de banco foram suspensas.
- A revisão corretiva `e908ac969fe1` restaura `outfit_usages` após a cadeia
  histórica, verificando a existência da tabela e do índice para não
  sobrescrever estruturas já presentes. O downgrade é não destrutivo para
  preservar dados potencialmente existentes.
- A configuração foi corrigida para `env.py` selecionar explicitamente o
  destino; a fixture de testes agora define `WARDROBE_DB_TARGET=test` durante
  `upgrade` e `check`. A validação final foi repetida exclusivamente no banco
  `wardrobe_ai_test`.
- `OutfitUsage` foi registrado em `app.models.__init__`; assim, o carregamento
  padrão de models pelo Alembic inclui a tabela na metadata e torna essa
  divergência verificável. No banco de testes, a cadeia foi aplicada até a
  revisão `e908ac969fe1` e `alembic check` não reportou operações pendentes.
- Na configuração original, o workflow executava Ruff e migrations no banco
  principal do serviço de CI, mas os testes usavam `POSTGRES_TEST_DB`; a fixture
  criava tabelas pelos models, não pelas migrations.
- O CI executa `pytest -v` sem cobertura e não exige um limiar de cobertura.
- A documentação de ambiente ainda descreve uma suíte inicial de dois testes,
  cita “HTTPX2” embora o projeto use `httpx`, e tem informações antigas sobre o
  health check. A documentação de banco também contém estado histórico que não
  representa o backend atual.

### 1.6. Validações iniciais executadas

| Comando/checagem | Resultado |
|---|---|
| `python -m pytest --collect-only -q -p no:cacheprovider` | 148 testes coletados antes das alterações |
| `python -m ruff check .` | Aprovado |
| `python -m ruff format --check .` | 107 arquivos já formatados |
| `python -m alembic heads` / `history` | Uma cabeça original; revisão aditiva `e908ac969fe1` adicionada depois |
| `python -m alembic check` | Sem operações reportadas, mas a metadata estava incompleta porque `OutfitUsage` não era registrado |
| Inspeção de metadados do banco de testes | Separado, nome marcado como teste, inicialmente vazio e sem `alembic_version` |

A primeira execução da fixture falhou em `alembic check`; a URL foi
sobrescrita por `env.py`, então a alteração ocorreu no banco da aplicação.
A segunda execução aplicou a revisão corretiva também nesse banco, mas os
testes que dependem do PostgreSQL falharam porque a URL de teste continuou sem
tabelas. Esses resultados não constituem validação da suíte no banco correto.
Após a falha, a execução de comandos conectados a banco foi interrompida a
pedido da responsável até haver autorização para retomar.

## 2. Plano de execução e andamento

| Etapa | Andamento |
|---|---|
| Banco/migrations | `upgrade head` e `alembic check` aprovados somente em `wardrobe_ai_test`. |
| Testes unitários e endpoints | Suíte completa aprovada; lacunas específicas permanecem identificadas na auditoria. |
| Autenticação e segurança | Novos casos adicionados e executados na suíte; a matriz de isolamento não cobre todas as operações de todos os recursos. |
| Cobertura | 73,25% de linhas, acima do limiar de 42,5%; branches não medidas. |
| Ruff/OpenAPI/documentação | Ruff aprovado, OpenAPI gerado em memória e documentação atualizada. |
| CI | Workflow remoto não executado nesta branch; validações locais equivalentes foram realizadas, salvo os passos dirigidos ao banco principal de CI. |

1. **Banco e migrations:** proteger explicitamente a separação entre banco da
   aplicação e banco de testes; validar `upgrade head` e consistência no banco
   isolado; fazer a suíte usar schema criado por migrations.
2. **Testes unitários:** cobrir caminhos relevantes sem duplicar testes de
   integração, em especial autenticação, serviços e cliente MET Norway.
3. **Integração de endpoints:** completar fluxos de sucesso, validação,
   persistência e erros sem substituir o banco real de teste por mocks.
4. **Segurança:** ampliar casos de autenticação, ciclo de vida de tokens,
   autorização e isolamento entre usuários.
5. **Cobertura:** declarar `pytest-cov`, produzir resumo de terminal e XML,
   aplicar meta de linhas baseada no baseline de 42,58%, sem omitir módulos.
6. **Qualidade e contrato:** executar Ruff, conferir OpenAPI gerado e atualizar
   a documentação diretamente relacionada.
7. **CI e validação final:** executar o conjunto completo, migrations e checks
   no banco apropriado; registrar comandos e resultados reais neste documento.

## 3. Estratégia de testes

A organização será mantida em `backend/tests/`:

- **Unitários:** funções e regras de negócio com entradas sintéticas; doubles
  somente para fronteiras externas ou quando o objetivo for isolado.
- **Integração:** `TestClient` com PostgreSQL de teste, incluindo migrations,
  persistência e contratos HTTP.
- **Segurança:** tokens inválidos, expirados ou revogados, autenticação
  necessária, acesso cruzado entre usuários e validação de payloads.
- **Banco:** aplicação da cadeia Alembic, constraints e rollback/isolamento de
  dados entre casos.
- **Arquivos e serviços externos:** fixtures temporárias para armazenamento;
  chamadas à rede externa não devem ser necessárias para a suíte determinística.

## 4. Ambiente e execução

Os comandos abaixo são executados a partir de `backend/`, com ambiente Python
configurado e PostgreSQL disponível. As variáveis locais devem vir do `.env` ou
do ambiente; valores de credenciais não devem ser documentados nem versionados.
`POSTGRES_TEST_DB` deve identificar um banco dedicado, distinto de
`POSTGRES_DB`. Os comandos Alembic foram validados em `wardrobe_ai_test`.

```powershell
python -m pip install -e ".[dev]"

# Direcione somente o Alembic ao banco de teste configurado.
$previousTarget = $env:WARDROBE_DB_TARGET
try {
    $env:WARDROBE_DB_TARGET = "test"
    python -m alembic upgrade head
    if ($LASTEXITCODE -ne 0) { throw "alembic upgrade head falhou" }
    python -m alembic check
    if ($LASTEXITCODE -ne 0) { throw "alembic check falhou" }
}
finally {
    $env:WARDROBE_DB_TARGET = $previousTarget
}

python -m pytest -v
python -m ruff check .
python -m ruff format --check .
```

O seletor `WARDROBE_DB_TARGET=test` instrui o Alembic a usar
`TEST_DATABASE_URL`; o Pytest também força esse destino para sua fixture de
migrations. O guard exige que o banco de teste e o banco da aplicação sejam
distintos. Confirme a configuração antes de executar qualquer migration.

`pytest` inclui cobertura por padrão e produz o resumo no terminal e
`coverage-phase12.xml`, sem sobrescrever os relatórios preexistentes.

## 5. Cobertura, critérios e metas

A referência inicial é 42,58% de linhas, sem cobertura de branches. A
configuração atual ativa cobertura de branches e exige pelo menos 70% de
cobertura total, sem exclusões. A execução final alcançou 78,1%; nenhum módulo,
arquivo ou linha de produção foi omitido.

Critérios:

- relatório resumido no terminal e relatório XML;
- dados em `.coverage-phase12`, XML em `coverage-phase12.xml` e HTML em
  `htmlcov/`, preservando os
  artefatos não rastreados `backend/.coverage` e `backend/coverage.xml` que já
  existiam;
- todos os módulos `app` incluídos na medição;
- suíte reproduzível, independente e sem dependência de dados reais;
- execução completa dos testes, lint, formatação, migrations e verificação do
  contrato OpenAPI;
- resultados e limitações finais registrados na seção 6.

## 6. Execução e resultados

### Alterações realizadas

- Fixture passou a aplicar e verificar migrations com Alembic e a recusar um
  banco com o mesmo nome do banco principal ou sem marcador `test`.
- `migrations/env.py` agora respeita uma URL fornecida pelo chamador e usa a URL
  da aplicação apenas como fallback.
- Revisão `e908ac969fe1` adiciona a estrutura `outfit_usages` que faltava na
  cadeia histórica e não remove essa tabela em downgrade.
- O health check em `test_main.py` usa o cliente/engine de testes.
- Armazenamento de imagens é isolado por teste em `tmp_path`.
- CI aplica e verifica migrations também no banco de testes.
- `OutfitUsage` agora é registrado pelo pacote de models usado pelo Alembic.
- Foram adicionados casos unitários de segurança, penteados e cliente MET
  Norway, além de novos casos de autenticação.
- `pyproject.toml` declara `pytest-cov`, habilita relatório de terminal/XML e
  define limiar de 42,5%, sem exclusões.

### Validações executadas

| Comando/checagem | Resultado |
|---|---|
| `WARDROBE_DB_TARGET=test python -m alembic upgrade head` | Aprovado somente em `wardrobe_ai_test`; cabeça `e908ac969fe1` |
| `WARDROBE_DB_TARGET=test python -m alembic check` | Aprovado; `No new upgrade operations detected` |
| `python -m pytest -q` | 203 aprovados em 18,50 s; zero avisos |
| Cobertura do Pytest | 78,1% total; 2.605/3.182 linhas e 377/638 branches; limiar 70% aprovado |
| `python -m ruff check .` | Aprovado |
| `python -m ruff format --check .` | Aprovado; 109 arquivos já formatados |
| `git diff --check` | Aprovado |
| OpenAPI gerado em memória | 37 paths; título e versão presentes |
| Grafo Alembic | Uma cabeça: `e908ac969fe1` |

Os avisos de depreciação Starlette HTTP 422 foram removidos substituindo a
constante depreciada por `HTTP_422_UNPROCESSABLE_CONTENT`, com o mesmo status
HTTP 422. Os principais módulos de prioridade foram elevados: penteados
87,4%, recomendações de looks 88,9%, cache meteorológico 79,2%; os repositórios
de penteado, maquiagem e análise de cores e o serviço de landmarks faciais
ficaram com cobertura integral no relatório.

### Bloqueio e pendências de validação

O banco `wardrobe_ai_test` foi o destino das migrations e dos casos de teste.
Durante a primeira repetição da suíte, a revisão do roteamento encontrou que a
fixture não selecionava `WARDROBE_DB_TARGET=test`; a fixture foi corrigida e
suíte, Ruff e Alembic foram reexecutados com seleção explícita. A execução de
upgrade no banco da aplicação, já na cabeça atual, não reportou migrations;
nenhum dado de usuário foi consultado. O risco de perda histórica em
`outfit_usages` descrito na seção 1.5 continua sem avaliação ou recuperação.
O workflow do GitHub Actions não foi executado remotamente. Não houve commit
nem PR.
