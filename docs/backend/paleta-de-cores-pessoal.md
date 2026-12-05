
# Etapa 11.4 — Paleta de cores pessoal

## Objetivo

Implementar uma funcionalidade de análise cromática estimada a partir
de uma fotografia facial enviada voluntariamente pela usuária.

A funcionalidade utiliza processamento local com MediaPipe, NumPy e
Pillow. Não depende da OpenAI API nem envia fotografias para serviços
externos de inteligência artificial.

## Arquitetura

A funcionalidade segue a arquitetura modular do backend:

- Model: representa os resultados persistidos.
- Schema: valida e define os contratos de entrada e saída.
- Repository: concentra as consultas ao PostgreSQL.
- Service: valida a imagem, executa a análise e coordena a persistência.
- Face Landmark Service: localiza pontos faciais com MediaPipe.
- API: disponibiliza as operações protegidas por autenticação.

## Processamento

1. A usuária envia uma fotografia frontal.
2. A API exige consentimento explícito.
3. O arquivo é validado por formato, tamanho e resolução.
4. A orientação EXIF é corrigida e os pixels são convertidos para RGB.
5. MediaPipe localiza pontos faciais.
6. O serviço extrai amostras aproximadas das bochechas e sobrancelhas.
7. As amostras são convertidas de sRGB para CIELAB.
8. Regras heurísticas estimam subtom e contraste.
9. O serviço gera grupos de cores sugeridas.
10. Somente o resultado e a data do consentimento são persistidos.

## Privacidade e segurança

- A análise exige autenticação.
- O consentimento é obrigatório em cada envio.
- A fotografia não é persistida no PostgreSQL.
- A fotografia não é enviada para APIs de terceiros.
- A aplicação não realiza reconhecimento facial.
- O resultado é sempre apresentado como estimativa.
- O histórico é isolado por profile_id.
- A usuária pode excluir individualmente os resultados.
- A API não aceita profile_id enviado pelo cliente.

Observação: uploads multipart podem utilizar armazenamento temporário
gerenciado pelo Starlette durante a requisição. O arquivo é fechado
imediatamente após a leitura. Em produção, o diretório temporário do
processo deve possuir permissões restritas.

## Modelo de dados

Tabela: color_analysis_results

Campos:

- id: UUID, chave primária.
- profile_id: UUID, referência ao perfil proprietário.
- palette: JSONB, grupos de cores sugeridas.
- undertone_estimate: subtom estimado.
- contrast_estimate: contraste estimado.
- confidence: indicador heurístico de consistência.
- model_version: versão do algoritmo.
- consented_at: momento do consentimento.
- created_at: data de criação.

A fotografia original não possui coluna ou referência de armazenamento.

## Endpoints

### POST /api/v1/color-analysis

Recebe uma fotografia e o consentimento.

Multipart fields:
- image: JPEG, PNG ou WEBP.
- consent: true.

Retorna o resultado estimado.

### GET /api/v1/color-analysis/latest

Retorna a análise mais recente do perfil autenticado.

### GET /api/v1/color-analysis

Lista o histórico de análises.

Query parameters:
- skip: quantidade de registros ignorados.
- limit: quantidade máxima de registros, até 50.

### DELETE /api/v1/color-analysis/{analysis_id}

Exclui um resultado pertencente ao perfil autenticado.

## Limitações conhecidas

O algoritmo atual não realiza colorimetria profissional.

A análise pode ser afetada por:

- iluminação ambiente;
- sombras;
- filtros;
- maquiagem;
- balanço de branco;
- qualidade da câmera;
- variações de exposição;
- obstruções no rosto.

A estimativa de subtom utiliza características cromáticas aproximadas
das regiões da pele. O contraste utiliza a diferença de luminosidade
entre pele e sobrancelhas.

A confiança é um indicador heurístico e não uma probabilidade
estatística de acerto.

A funcionalidade não deve afirmar uma estação sazonal definitiva.

## Decisões técnicas

- MediaPipe foi escolhido para localizar regiões faciais localmente.
- Pillow foi mantido para validação e manipulação de imagens.
- NumPy foi escolhido para os cálculos numéricos.
- CIELAB foi utilizado para separar luminosidade e eixos cromáticos.
- JSONB permite evoluir os grupos de cores sem alterar a estrutura
  relacional a cada nova categoria.
- A fotografia não é armazenada.
- Os resultados são versionados pelo campo model_version.
- O histórico pode ser excluído individualmente pela usuária.

## Próximas evoluções possíveis

- Avaliação com conjunto de fotografias de referência autorizadas.
- Calibração de cor com cartão de referência.
- Análise de iluminação e balanço de branco.
- Comparação de resultados em diferentes fotografias.
- Integração da paleta pessoal com as cores das peças do closet.
- Sugestões de combinações baseadas na paleta e nas preferências.
- Revisão manual do resultado pela usuária.

Essas evoluções não devem transformar uma estimativa visual em
uma afirmação definitiva sobre a aparência da pessoa.
