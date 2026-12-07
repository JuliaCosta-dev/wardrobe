# Fase 12 — Testes e Qualidade

**Área:** Backend  
**Período:** 05/12/2026 a 06/12/2026  
**Branch de trabalho:** `feature/backend-quality-hardening`  
**Base:** `develop` em `15663c0`  
**Revisão atual do banco:** `e908ac969fe1`  
**Status:** Implementação e validações locais concluídas. Commit, execução remota do CI e investigação do incidente histórico de `outfit_usages` permanecem pendentes.

---

## 1. Auditoria inicial

### 1.1. Escopo e método

Foram inspecionados os módulos do backend, testes, dependências, configurações, workflow de CI, documentação de infraestrutura e ambiente, migrations e estado dos bancos configurados.

Nenhum dado de usuário foi consultado.

O worktree já estava na branch solicitada, alinhada ao commit de `develop`.

Os arquivos não rastreados `backend/.coverage` e `backend/coverage.xml` existiam antes da execução e foram preservados.

### 1.2. Testes existentes e lacunas

Na auditoria inicial, o Pytest coletou **148 testes** em 15 módulos com testes. Existiam 17 arquivos `test_*.py`, sendo que `test_hairstyles.py` e `test_met_no_client.py` estavam vazios.

Havia testes de integração HTTP e persistência para autenticação básica, perfis, peças, imagens, looks, favoritos, utilizações e feedback. Também existiam testes unitários para partes dos algoritmos de recomendação, análise de imagem, recomendação de maquiagem e extração de previsão meteorológica.

As principais lacunas identificadas foram:

- Ausência de testes executáveis do cliente MET Norway e dos endpoints de recomendações de penteados.
- Ausência de fluxo HTTP completo de sucesso para recomendações de looks.
- Cobertura insuficiente de cenários de autenticação, como tokens inválidos, expirados ou de tipo incorreto, usuário inativo e login bem-sucedido.
- Cobertura incompleta do ciclo de vida de refresh tokens.
- Necessidade de ampliar os testes de autorização e isolamento entre usuários.
- Ausência de validação automatizada de constraints, cascatas e aplicação das migrations no banco de testes.
- Uso de doubles em alguns testes de serviços, sem cobertura equivalente dos fluxos reais de integração.

### 1.3. Cobertura inicial

O XML preexistente registrava **1.354 de 3.180 linhas cobertas (42,58%)**.

Esse valor foi utilizado como referência histórica, não como baseline reproduzido durante a auditoria. A cobertura de branches não estava habilitada.

Resumo por camada no relatório encontrado:

| Camada | Cobertura de linhas |
|---|---:|
| API v1 | 42,14% |
| Repositórios | 29,87% |
| Serviços | 20,04% |
| Schemas | 87,93% |
| Models | 99,68% |

As maiores lacunas estavam nos serviços, repositórios e fluxos HTTP dos endpoints.

O percentual elevado dos models refletia principalmente sua importação e não comprovava, por si só, a integridade das constraints no PostgreSQL.

### 1.4. Isolamento, autenticação e integridade

Na configuração original:

- `tests/conftest.py` utilizava `Base.metadata.drop_all/create_all` para preparar a suíte, sem validar a cadeia Alembic.
- Não havia uma proteção explícita suficiente contra a utilização acidental do banco principal.
- O `test_main.py` instanciava `TestClient` diretamente, enquanto o health check utilizava o engine normal da aplicação.
- O isolamento do armazenamento de imagens estava restrito a `test_garment_images.py`.
- A cobertura de isolamento entre usuários variava conforme o recurso e precisava ser ampliada para operações de escrita.

Os payloads observados eram sintéticos e as imagens eram geradas pelos próprios testes. Nenhum segredo foi incluído na auditoria.

### 1.5. Dependências, configuração, migrations e CI

A auditoria inicial identificou:

- `backend/pyproject.toml` declarava pytest, HTTPX e Ruff no extra `dev`, mas não declarava `pytest-cov`.
- `pytest-cov` estava instalado localmente, mas não era uma dependência reproduzível em CI.
- Não foi encontrado `pydantic.toml` na raiz nem em `backend/` durante a inspeção inicial. Nenhum arquivo Pydantic foi alterado.
- A cadeia original possuía 14 revisões, uma raiz e uma única cabeça (`f5b8b2cfef58`).
- `OutfitUsage` não estava registrado em `app.models.__init__`, impedindo que a metadata carregada pelo Alembic identificasse corretamente sua tabela.
- A revisão `d30d782fe0d7` removia `outfit_usages`, sem revisão posterior que restaurasse a tabela, embora o model e os endpoints atuais ainda dependessem dela.
- `migrations/env.py` sobrescrevia a URL recebida e apontava sempre para `DATABASE_URL`, comprometendo a separação entre banco de aplicação e banco de testes.
- O workflow original executava migrations no banco principal do serviço de CI, enquanto os testes utilizavam `POSTGRES_TEST_DB`.
- O CI executava `pytest -v` sem cobertura e sem exigir um limiar mínimo.
- A documentação de ambiente e banco continha informações desatualizadas.

#### Incidente identificado durante a execução

A primeira execução da fixture pretendia migrar o banco de testes, mas `migrations/env.py` sobrescreveu a URL e executou `upgrade head` no banco da aplicação.

Posteriormente, a verificação identificou a ausência da tabela `outfit_usages`, consequência da divergência histórica na cadeia de migrations.

Uma revisão corretiva, `e908ac969fe1`, foi criada para restaurar a estrutura de `outfit_usages`, verificando previamente a existência da tabela e do índice.

O downgrade foi implementado de forma não destrutiva para evitar a remoção de estruturas que poderiam conter dados existentes.

Também foram corrigidos:

- O roteamento de URLs do Alembic.
- A seleção explícita do banco de testes.
- O registro de `OutfitUsage` no pacote de models.
- A fixture responsável por aplicar e verificar migrations.

A documentação registra que existe um risco histórico de perda de registros durante a execução anterior. A existência e a extensão de eventual perda ainda não foram avaliadas. Nenhum conteúdo de usuário foi consultado.

### 1.6. Validações iniciais

| Comando/checagem | Resultado inicial |
|---|---|
| `python -m pytest --collect-only -q -p no:cacheprovider` | 148 testes coletados |
| `python -m ruff check .` | Aprovado |
| `python -m ruff format --check .` | 107 arquivos formatados |
| `python -m alembic heads` / `history` | Uma cabeça original |
| `python -m alembic check` | Sem operações reportadas, mas metadata incompleta |
| Inspeção do banco de testes | Banco separado, inicialmente vazio e sem `alembic_version` |

Os resultados iniciais não foram considerados validação completa da suíte porque a URL do Alembic estava sendo sobrescrita e as migrations não estavam sendo aplicadas corretamente ao banco de testes.

---

## 2. Objetivos e plano de execução

A Fase 12 teve como objetivo elevar a confiabilidade do backend por meio de testes reproduzíveis, validação de banco de dados, cobertura mensurável e integração com o processo de CI.

O plano foi dividido nas seguintes etapas:

| Etapa | Objetivo | Resultado |
|---|---|---|
| 12.1 | Auditar testes e arquitetura | Concluída |
| 12.2 | Validar banco de testes e migrations | Concluída localmente |
| 12.3 | Ampliar testes unitários | Concluída |
| 12.4 | Ampliar testes de integração HTTP | Concluída dentro do escopo implementado |
| 12.5 | Ampliar testes de segurança | Concluída dentro do escopo implementado |
| 12.6 | Configurar cobertura | Concluída |
| 12.7 | Validar Ruff, OpenAPI e documentação | Concluída localmente |
| 12.8 | Validação final e CI | Validação local concluída; CI remoto pendente |

### 2.1. Estratégia adotada

A implementação priorizou:

1. Corrigir a separação entre banco da aplicação e banco de testes.
2. Fazer a suíte utilizar migrations reais do Alembic.
3. Completar testes unitários e de integração.
4. Ampliar cenários de autenticação, autorização e isolamento.
5. Configurar cobertura de linhas e branches.
6. Estabelecer um limite mínimo de cobertura.
7. Validar formatação, lint, migrations e contrato OpenAPI.
8. Documentar os resultados e as limitações encontradas.

---

## 3. Organização e estratégia de testes

Os testes permanecem organizados em `backend/tests/`.

### 3.1. Testes unitários

Validam funções e regras de negócio de forma isolada.

São utilizados para verificar:

- Regras de recomendação.
- Análise de cores.
- Recomendações de maquiagem e penteados.
- Tratamento de dados meteorológicos.
- Serviços de armazenamento e processamento.
- Regras de validação e transformação.

Doubles são utilizados quando o objetivo é isolar uma fronteira externa ou uma regra específica. Eles não substituem testes de integração necessários.

### 3.2. Testes de integração

Utilizam `TestClient` e PostgreSQL de teste para validar:

- Respostas HTTP.
- Autenticação e autorização.
- Validação de payloads.
- Persistência.
- Comportamento dos repositórios.
- Integração entre endpoints e serviços.

### 3.3. Testes de segurança

Abrangem cenários como:

- Acesso a endpoints protegidos sem autenticação.
- Tokens inválidos, expirados ou inadequados.
- Validação do acesso aos próprios recursos.
- Tentativas de acesso cruzado entre usuários.
- Proteção dos dados vinculados ao perfil autenticado.

A cobertura implementada não deve ser interpretada como prova formal de ausência de vulnerabilidades. Ela representa os cenários automatizados efetivamente testados.

### 3.4. Banco de dados

A suíte utiliza um banco PostgreSQL dedicado a testes.

A preparação do banco passou a contemplar:

- Aplicação da cadeia Alembic.
- Verificação de consistência entre models e schema.
- Proteção contra utilização acidental do banco principal.
- Separação entre dados de teste e dados da aplicação.
- Isolamento entre casos de teste.

### 3.5. Arquivos e integrações externas

O armazenamento utilizado pelos testes deve ser temporário e isolado.

As chamadas externas não devem ser necessárias para executar a suíte determinística. Integrações com serviços externos são testadas com respostas controladas quando o objetivo é validar o comportamento local do sistema.

---

## 4. Configuração e execução

### 4.1. Dependências

A ferramenta `pytest-cov` foi declarada nas dependências de desenvolvimento do projeto, permitindo reproduzir a configuração localmente e no CI.

Instalação, a partir de `backend/`:

```powershell
python -m pip install -e ".[dev]"
```

### 4.2. Banco de testes

A variável `WARDROBE_DB_TARGET=test` direciona o Alembic ao banco de testes configurado por `TEST_DATABASE_URL`.

O banco de testes deve ser dedicado e diferente do banco utilizado pela aplicação.

Antes de executar migrations, confirme a configuração das variáveis de ambiente e a identidade do banco de destino.

Comandos utilizados:

```powershell
$previousTarget = $env:WARDROBE_DB_TARGET

try {
    $env:WARDROBE_DB_TARGET = "test"

    python -m alembic upgrade head

    if ($LASTEXITCODE -ne 0) {
        throw "alembic upgrade head falhou"
    }

    python -m alembic check

    if ($LASTEXITCODE -ne 0) {
        throw "alembic check falhou"
    }
}
finally {
    $env:WARDROBE_DB_TARGET = $previousTarget
}
```

A fixture de testes também seleciona explicitamente o destino de teste durante a preparação e a validação do banco.

### 4.3. Execução da suíte

```powershell
python -m pytest
```

A configuração atual executa a cobertura junto com a suíte.

### 4.4. Validações de qualidade

```powershell
ruff check .
ruff format --check .
```

Para validar também o estado das migrations:

```powershell
alembic current
alembic heads
alembic check
```

Todos os comandos devem ser executados a partir de `backend/`, com o ambiente virtual ativado e as variáveis de ambiente apropriadas.

---

## 5. Cobertura de testes

### 5.1. Meta definida

A cobertura inicial registrada foi de 42,58% de linhas.

Foi estabelecido um limite mínimo de **70% de cobertura total**, com medição de branches habilitada.

A meta foi escolhida para representar uma evolução significativa em relação ao baseline, sem exigir cobertura artificial de caminhos irrelevantes ou difíceis de alcançar.

Nenhum módulo de produção foi excluído para inflar o resultado.

### 5.2. Relatórios

A configuração produz:

- Resumo de cobertura no terminal.
- Relatório XML em `coverage-phase12.xml`.
- Relatório HTML em `htmlcov/`.
- Dados de cobertura no arquivo configurado pelo projeto.

Os relatórios gerados são artefatos de validação e não devem ser versionados desnecessariamente.

### 5.3. Resultado final

<badge color="success">Meta de 70% superada</badge>

| Indicador | Resultado |
|---|---:|
| Cobertura total | **94,25%** |
| Cobertura de linhas | **95,6%** |
| Cobertura de branches | **87,3%** |
| Linhas analisadas | 3.189 |
| Linhas não cobertas | 139 |
| Branches analisadas | 638 |
| Branches parcialmente cobertas | 73 |
| Arquivos totalmente cobertos ignorados na listagem detalhada | 43 |
| Meta mínima configurada | 70% |

A cobertura total de 94,25% considera a medição combinada apresentada pelo relatório. Os percentuais de linhas e branches são indicadores separados.

A decisão foi aceitar o resultado de 94,25%, sem perseguir 100% artificialmente.

### 5.4. Módulos com cobertura abaixo de 90%

Os seguintes módulos permaneceram abaixo de 90% na execução final:

| Módulo | Cobertura |
|---|---:|
| `app/api/v1/auth.py` | 85,9% |
| `app/api/v1/hairstyles.py` | 87,2% |
| `app/api/v1/makeup.py` | 87,1% |
| `app/api/v1/profile.py` | 83,3% |
| `app/integrations/weather/met_no_client.py` | 88,5% |
| `app/repositories/outfit_repository.py` | 83,1% |
| `app/repositories/profile_repository.py` | 81,2% |
| `app/services/garment_image_service.py` | 86,7% |
| `app/services/outfit_generator.py` | 83,8% |
| `app/services/outfit_service.py` | 81,5% |
| `app/services/recommendation_service.py` | 88,9% |

Esses valores não representam falhas na suíte. São caminhos que não foram executados pelos testes atuais e que podem ser considerados em futuras melhorias.

A cobertura de 100% não é um requisito desta fase.

---

## 6. Alterações realizadas

### 6.1. Infraestrutura de testes e banco

- A fixture passou a aplicar e verificar migrations com Alembic.
- Foi adicionada proteção contra utilização do banco principal durante testes.
- `migrations/env.py` passou a respeitar o destino fornecido pelo chamador, utilizando a URL da aplicação apenas como fallback.
- `WARDROBE_DB_TARGET=test` passou a selecionar explicitamente o banco de testes.
- `OutfitUsage` foi registrado em `app.models.__init__`.
- A revisão `e908ac969fe1` restaura a estrutura `outfit_usages` ausente na cadeia histórica.
- O downgrade da revisão corretiva foi implementado de maneira não destrutiva.
- O health check em `test_main.py` passou a utilizar o ambiente de testes.
- O armazenamento de imagens passou a ser isolado por teste utilizando `tmp_path`.

### 6.2. Testes

Foram ampliados os testes relacionados a:

- Autenticação e segurança.
- Recomendações de penteados.
- Cliente MET Norway.
- Recomendações de looks.
- Endpoints e persistência.
- Repositórios e serviços.
- Isolamento e autorização.

A suíte passou de 148 testes coletados na auditoria inicial para 333 testes aprovados na validação final.

### 6.3. Cobertura e qualidade

- `pytest-cov` foi declarado como dependência.
- A cobertura de branches foi habilitada.
- O limite mínimo de cobertura foi estabelecido em 70%.
- Relatórios de terminal, XML e HTML foram configurados.
- O Ruff foi executado sobre o projeto.
- A formatação foi validada.
- O contrato OpenAPI foi gerado e inspecionado em memória.

### 6.4. CI

A configuração do workflow foi ajustada para contemplar migrations e verificações no banco de testes.

Entretanto, a execução remota do GitHub Actions nesta branch ainda não foi confirmada. A validação local não substitui essa confirmação.

---

## 7. Validação final

### 7.1. Testes automatizados

Comando:

```powershell
pytest
```

Resultado:

```text
333 passed in 21.60s
```

Todos os 333 testes foram aprovados.

### 7.2. Cobertura

Resultado:

```text
Required test coverage of 70% reached.
Total coverage: 94.25%
```

Relatórios gerados:

```text
Coverage HTML written to dir htmlcov
Coverage XML written to file coverage-phase12.xml
```

### 7.3. Ruff

Comandos:

```powershell
ruff check .
ruff format --check .
```

Resultados:

```text
All checks passed!
120 files already formatted
```

Também foram executados:

```powershell
ruff check app tests
ruff format --check app tests
```

Resultados:

```text
All checks passed!
103 files already formatted
```

### 7.4. Alembic

Comandos:

```powershell
alembic current
alembic heads
alembic check
```

Resultados:

```text
e908ac969fe1 (head)
e908ac969fe1 (head)
No new upgrade operations detected.
```

A revisão atual do banco corresponde à única cabeça da cadeia de migrations.

### 7.5. Resumo das validações

| Validação | Resultado |
|---|---|
| Pytest | 333 aprovados |
| Cobertura total | 94,25% |
| Cobertura de linhas | 95,6% |
| Cobertura de branches | 87,3% |
| Meta mínima de cobertura | Aprovada |
| Ruff check | Aprovado |
| Ruff format | Aprovado |
| Alembic current | Aprovado |
| Alembic heads | Aprovado |
| Alembic check | Aprovado |
| Relatório HTML | Gerado |
| Relatório XML | Gerado |
| OpenAPI | 37 paths inspecionados na validação anterior |
| GitHub Actions remoto | Pendente de confirmação |

---

## 8. Pendências e limitações

### 8.1. Incidente histórico de `outfit_usages`

A revisão corretiva `e908ac969fe1` foi criada e validada no banco de testes.

Entretanto, permanece sem avaliação a possível perda de registros durante a execução anterior de migrations no banco da aplicação.

Essa questão deve ser investigada separadamente, com cuidado para não executar operações destrutivas ou consultar dados sem necessidade.

A aprovação da suíte não comprova que eventuais registros históricos foram recuperados.

### 8.2. GitHub Actions

O workflow remoto ainda precisa ser executado e aprovado na branch `feature/backend-quality-hardening`.

A aprovação local dos testes, Ruff e Alembic não comprova, isoladamente, que o ambiente remoto está funcionando corretamente.

### 8.3. Cobertura residual

A cobertura final de 94,25% foi considerada suficiente para o encerramento técnico desta etapa.

Os caminhos não cobertos foram aceitos como débito técnico documentado. Não há necessidade de adicionar testes apenas para alcançar 100%.

---

## 9. Critérios de conclusão

| Critério | Estado |
|---|---|
| Auditoria inicial documentada | Concluído |
| Banco de testes isolado | Concluído localmente |
| Migrations aplicadas ao banco de testes | Concluído |
| Alembic check | Aprovado |
| Testes unitários e de integração | 333 aprovados |
| Testes de segurança | Executados na suíte |
| Cobertura configurada | Concluído |
| Cobertura acima de 70% | 94,25% |
| Ruff check | Aprovado |
| Ruff format | Aprovado |
| Relatórios de cobertura | Gerados |
| OpenAPI | Inspecionado |
| Documentação | Atualizada |
| Commit | Pendente |
| GitHub Actions remoto | Pendente |
| Investigação do incidente histórico | Pendente |

### Status de encerramento

A implementação técnica e as validações locais da Fase 12 foram concluídas com sucesso.

A cobertura final de 94,25% foi aceita, superando a meta de 70%. Os 333 testes foram aprovados, o Ruff não identificou problemas e o Alembic confirmou que o banco está alinhado à cabeça atual das migrations.

A fase pode ser considerada **tecnicamente concluída em ambiente local**, mas seu encerramento administrativo ainda depende do commit, da confirmação do CI remoto e do registro formal da investigação do incidente histórico de `outfit_usages`.

---

## 10. Próximos passos

1. Revisar o `git diff` e confirmar que relatórios temporários não serão versionados.
2. Atualizar e conferir os documentos relacionados a testes, ambiente e banco de dados.
3. Criar o commit:

```powershell
git add .
git commit -m "test(backend): harden suite and enforce coverage"
```

4. Enviar a branch ao GitHub.
5. Verificar o resultado do GitHub Actions.
6. Investigar separadamente o incidente histórico de `outfit_usages`.
7. Após aprovação, abrir PR para `develop`.

**Branch:** `feature/backend-quality-hardening`  
**Commit sugerido:** `test(backend): harden suite and enforce coverage`  
**Próxima fase:** Fase 13 — Preparação para produção.