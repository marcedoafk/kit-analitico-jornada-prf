# Dicionário de dados do Kit Analítico

O cadastro do Kit tem **53 entradas**: 37 campos do CSV da PRF e 16 campos de controle ou de análise. A definição usada pelo aplicativo está em [`kit/dicionario.py`](../kit/dicionario.py). A documentação oficial da origem está no [portal da PRF](https://www.gov.br/prf/pt-br/acesso-a-informacao/dados-abertos/dicionario-acidentes).

Os tipos abaixo descrevem a interface analítica. A coluna física pode ter outro nome ou tipo após o tratamento. A escala nominal distingue categorias; a ordinal preserva uma ordem; a intervalar compara diferenças; a de razão admite razão entre valores quando a origem da escala faz sentido para a pergunta. Identificadores não são medidas, mesmo quando armazenados como inteiros.

## 37 campos da extração original

| Campo no CSV | Tipo no catálogo · escala | Unidade ou origem | Significado e domínio |
|---|---|---|---|
| `id` | texto · nominal | ocorrência | Identificador; convertido a `id_num`. |
| `pesid` | texto · nominal | pessoa | Identificador da pessoa; convertido a `pesid_num`. |
| `data_inversa` | data · intervalar | ocorrência | Data do sinistro. O CSV observado usa ISO, embora o dicionário oficial descreva `dd/mm/aaaa`. Vista: `data`. |
| `dia_semana` | texto · nominal | ocorrência | Sete dias da semana. |
| `horario` | hora · intervalar | ocorrência | Hora do registro no dia; no resumo usa minutos desde meia-noite. |
| `uf` | texto · nominal | ocorrência | Sigla de uma das 27 UFs. |
| `br` | inteiro · nominal | ocorrência | Número da rodovia federal; não calcular médias de códigos BR. |
| `km` | real · razão | ocorrência | Marco quilométrico; mínimo documentado de 0,1 km. Vista: `km_num`; zero é tratado como ausente. |
| `municipio` | texto · nominal | ocorrência | Município do sinistro; `municipio_limpo` normaliza espaços. Combine com UF quando necessário. |
| `causa_principal` | texto · nominal | linha; causa na vista analítica | `Sim`/`Não` na origem; a vista `causas` apresenta o indicador booleano. |
| `causa_acidente` | texto · nominal | linha de causa | Causa presumível registrada; para comparar categorias tratadas, use `causa_harmonizada`. |
| `ordem_tipo_acidente` | inteiro · ordinal | linha de causa/tipo | Sequência de eventos (1–15 nos CSVs locais). `causas` retém a menor ordem por combinação. |
| `tipo_acidente` | texto · nominal | linha | Tipo do evento, por exemplo colisão ou tombamento; use `tipo_harmonizado` para recortes comparáveis. |
| `classificacao_acidente` | texto · ordinal | ocorrência | Sem vítimas, com vítimas feridas ou fatais; pode estar ausente. Gravidade declarada. |
| `fase_dia` | texto · ordinal | ocorrência | Amanhecer, pleno dia, anoitecer ou plena noite. |
| `sentido_via` | texto · nominal | ocorrência | Crescente ou decrescente; pode estar ausente após tratamento. |
| `condicao_metereologica` | texto · nominal | ocorrência | Condição registrada, como chuva ou céu claro. O nome preserva a grafia do CSV. |
| `tipo_pista` | texto · nominal | ocorrência | Simples, dupla ou múltipla. |
| `tracado_via` | texto · nominal | ocorrência | Traçado e declive; termos normalizados em `tracado_via_ordenado`. |
| `uso_solo` | texto · nominal | ocorrência | `Sim` para área urbana e `Não` para rural, segundo o dicionário da fonte. |
| `id_veiculo` | texto · nominal | veículo | Identificador convertido a `id_veiculo_num`. |
| `tipo_veiculo` | texto · nominal | veículo | Categoria registrada, como automóvel, motocicleta ou caminhão. |
| `marca` | texto · nominal | veículo | Marca do veículo; vista: `marca_limpa`. |
| `ano_fabricacao_veiculo` | inteiro · intervalar | veículo | Ano de fabricação; domínio tratado de 1950 ao ano do sinistro. Vista: `ano_fabricacao`. |
| `tipo_envolvido` | texto · nominal | pessoa | Papel, como condutor, passageiro ou pedestre. |
| `estado_fisico` | texto · ordinal | pessoa | Ileso, lesões leves, lesões graves ou óbito; pode estar ausente. |
| `idade` | inteiro · razão | pessoa | Anos completos, de 0 a 110 na base tratada; `-1` indica ausência. Vista: `idade_num`. |
| `sexo` | texto · nominal | pessoa | Sexo informado no registro; códigos de ausência passam pelo tratamento. |
| `ilesos` | inteiro · razão | pessoa | Indicador 0/1 de ileso. |
| `feridos_leves` | inteiro · razão | pessoa | Indicador 0/1 de lesão leve. |
| `feridos_graves` | inteiro · razão | pessoa | Indicador 0/1 de lesão grave. |
| `mortos` | inteiro · razão | pessoa | Indicador 0/1 de óbito. Somar nas linhas do CSV infla a contagem. |
| `latitude` | real · razão no catálogo | ocorrência | Coordenada em graus; vista: `latitude_num`. Use para localização, sem interpretar razões ou CV como medidas geográficas. |
| `longitude` | real · razão no catálogo | ocorrência | Coordenada em graus; vista: `longitude_num`. Vale a mesma ressalva de latitude. |
| `regional` | texto · nominal | ocorrência | Regional da PRF; a circunscrição pode divergir da UF do sinistro. |
| `delegacia` | texto · nominal | ocorrência | Delegacia da PRF. |
| `uop` | texto · nominal | ocorrência | Unidade operacional da PRF. |

## Campos de controle e derivados

| Campo | Tipo · escala | Unidade | Significado e domínio |
|---|---|---|---|
| `ano` | inteiro · ordinal | ocorrência/partição | Ano do arquivo, de 2017 a 2025. |
| `linha` | inteiro · ordinal | linha | Posição no CSV anual, começando em 1 após o cabeçalho. |
| `causa_harmonizada` | texto · nominal | causa | Causa após as equivalências documentadas em T08. |
| `tipo_harmonizado` | texto · nominal | causa | Tipo após as equivalências documentadas em T08. |
| `mes` | inteiro · ordinal | ocorrência | Mês, de 1 a 12. |
| `trimestre` | inteiro · ordinal | ocorrência | Trimestre, de 1 a 4. |
| `hora` | inteiro · ordinal | ocorrência | Hora cheia, de 0 a 23. |
| `ano_mes` | texto · ordinal | ocorrência | Chave `AAAAMM` para ordenação cronológica. |
| `faixa_etaria` | texto · ordinal | pessoa | 0–17, 18–24, 25–34, 35–44, 45–54, 55–64 e 65+. |
| `pessoas_n` | inteiro · razão | ocorrência | Pessoas com chave distinta na ocorrência; ≥ 0. |
| `mortos_n` | inteiro · razão | ocorrência | Pessoas distintas classificadas com óbito; ≥ 0. |
| `feridos_graves_n` | inteiro · razão | ocorrência | Pessoas distintas classificadas com lesão grave; ≥ 0. |
| `feridos_leves_n` | inteiro · razão | ocorrência | Pessoas distintas classificadas com lesão leve; ≥ 0. |
| `veiculos_n` | inteiro · razão | ocorrência | Veículos com chave distinta na ocorrência; ≥ 0. |
| `tem_moto` | inteiro · nominal | ocorrência | 1 se há veículo classificado como `Motocicleta`; 0 caso contrário. Um sinistro com moto pode ter envolvidos em outros veículos. |
| `idade_veiculo` | inteiro · razão | veículo | Ano do arquivo menos ano de fabricação válido, em anos. |

## Como ler completude e granularidade

- A completude usa a vista analítica em que o campo pode ser medido; campos brutos de rastreio podem usar `linhas`. Confira `n` na mesma linha da tabela antes de comparar percentuais.
- A ausência analítica corresponde a `NULL` no campo consultado. Indicadores de lesão na vista de pessoas usam zero para indicador nulo; para revisar a ausência original, consulte o CSV ou o tratamento registrado.
- Campos relacionados podem virar filtros de existência sem serem variáveis analisáveis no grão atual. Use o seletor da Biblioteca para confirmar quais variáveis o recorte permite.
- A fonte local é a extração **por pessoa com todas as causas e tipos**. As vistas por ocorrência, pessoa ou veículo são construídas pelo Kit; não são cópias das outras publicações da PRF.

Veja [unidades de observação e convenções estatísticas](kit-analitico.md#4-unidade-de-observação-e-convenções-estatísticas) para escolher denominadores e interpretar repetições.
