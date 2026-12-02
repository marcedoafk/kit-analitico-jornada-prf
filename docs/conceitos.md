# Entenda cada parte do Kit

Este guia explica o que cada recurso faz, quando usar e como ler o resultado. Use o seletor acima para ir direto ao assunto. Os exemplos pequenos são didáticos; o exemplo do Ceará na seção final vem da base tratada da Jornada.

## 1. Comece pela pergunta

Antes de escolher um gráfico ou uma fórmula, escreva a pergunta com **objeto, recorte e medida**. Por exemplo: “Qual foi a **idade média** das **pessoas envolvidas** em sinistros registrados no **Ceará em 2025**?”. Isso define a medida (média), a variável (idade), a unidade (pessoa) e os filtros (UF e ano).

| Termo do Kit | O que significa | Exemplo |
|---|---|---|
| Base ou fonte | Conjunto de registros consultado. | Base tratada da Jornada. |
| Versão da base | Cópia identificada dos dados após uma execução de tratamento. | Um Parquet produzido ao importar 2025. |
| Unidade de observação | O que cada linha analítica representa e o que a contagem conta. | Uma pessoa envolvida. |
| Variável | Característica registrada ou calculada para cada unidade. | `idade` da pessoa. |
| Recorte | Parte da base que responde à pergunta. | Ceará, 2025. |
| Filtro | Condição que uma unidade deve satisfazer para entrar no recorte. | `UF = CE` ou `idade entre 18 e 29`. |
| Grupo | Subdivisão que você quer comparar dentro do recorte. | Dois resultados separados, um para CE e outro para PR. |
| Denominador | Total usado em uma divisão. É o universo ao qual a porcentagem se refere. | 10 de 40 = 25%; 10 de 100 = 10%. |
| Evidência | Arquivos que mostram quais dados, consulta e parâmetros produziram a resposta. | SQL, CSV e metadados da análise. |

**Filtro e grupo resolvem coisas diferentes.** Filtrar por CE e PR produz um recorte reunindo os dois estados. Separar por UF e escolher CE e PR produz dois resultados, cada um com seu próprio total.

## 2. Catálogo: o que a base mede

O catálogo é o lugar para verificar se a base tem a variável certa e em que unidade ela pode ser interpretada. **Tipo de dado** informa como o valor é representado (texto, inteiro, real, data ou hora). **Escala de mensuração** informa quais operações fazem sentido. A BR pode aparecer como inteiro, mas `116` e `101` são códigos: a média desses códigos não representa uma rodovia real.

| Escala | Pergunta que a escala permite | Exemplo e uso |
|---|---|---|
| Nominal | Os itens são da mesma categoria ou de categorias diferentes? | UF, tipo de pista e sexo registrado: contagens, proporções, moda e barras. |
| Ordinal | Uma categoria vem antes ou depois de outra? | Níveis de gravidade: mantenha a ordem; a distância entre níveis não é medida. |
| Intervalar | Qual é a diferença entre dois valores? | Entre 2010 e 2020 há dez anos; o ano 2020 não representa “o dobro” de 1010 em idade. |
| Razão | Além da diferença, uma razão faz sentido? | Idade em anos: 40 anos correspondem ao dobro de 20 anos. O contexto ainda importa: a razão entre marcos de km não mede distância percorrida. |

**Domínio** é o conjunto de valores esperados ou válidos. Por exemplo, UF deve ser uma sigla válida; a idade tratada aceita de zero a 110 anos. **Volumetria** é a quantidade de unidades em cada ano. **Completude** mostra o que está preenchido para determinada variável: 20 ausentes em 100 unidades correspondem a 20% de ausência. O denominador deve ser o da própria variável e unidade.

| Unidade | Exemplo de pergunta | Cuidado |
|---|---|---|
| Ocorrência | Quantos sinistros tiveram pelo menos um óbito? | Conte cada sinistro uma vez, com `mortos_n >= 1`. |
| Pessoa | Quantas pessoas tiveram óbito registrado? | Conte pessoas com `mortos = 1`. Um sinistro pode ter mais de uma. |
| Veículo | Quantas motocicletas estavam envolvidas? | Conte veículos com o tipo correspondente. |
| Ocorrência × causa × tipo | Quais combinações de causa e tipo aparecem com maior frequência? | Um sinistro pode aparecer em mais de uma combinação. |
| Linha de origem | De onde saiu um dado que precisa ser conferido? | Use para rastrear. Repetições na extração não equivalem a novas ocorrências. |

**Exemplo:** se um sinistro envolver três pessoas e cada pessoa estiver registrada em duas combinações de causa e tipo, podem existir seis linhas. O universo continua sendo um sinistro e três pessoas, conforme a pergunta.

## 3. Importação e tratamento: o que muda

O **CSV** é o arquivo de origem, em texto delimitado. O **Parquet** é o formato de consulta, colunar: o DuckDB pode ler apenas as colunas de que precisa. O **DuckDB** é o motor que calcula contagens, filtros e medidas; o **Streamlit** é a interface que você usa no navegador.

- **Ausente (`NULL`):** o valor não está disponível para aquela análise. A idade `-1` é um código de ausência da PRF; idade `0`, por sua vez, pode ser válida.
- **Padronização:** uniformiza representação ou escrita. Converter `12,5` para o número `12.5` muda o formato, não a quilometragem. A harmonização de categorias combina somente equivalências previstas no tratamento.
- **Inconsistência:** registros que não combinam com uma regra ou com outro campo. O sinalizador registra o problema para conferência, sem presumir qual valor está correto.
- **Duplicata exata:** repetição integral de um registro, desconsiderando a posição no arquivo. Uma pessoa repetida em duas combinações diferentes de causa e tipo não é necessariamente uma duplicata exata.
- **Extremo estatístico:** valor longe dos demais. Uma idade alta pode ser válida. Um valor fora do domínio pode ser erro cadastral. A primeira situação pede interpretação; a segunda segue a regra de tratamento.
- **Manifesto e SHA-256:** o manifesto descreve entradas, código e produtos da importação. O SHA-256 funciona como uma impressão digital do arquivo: se o conteúdo mudar, o hash muda.
- **Arredondamento na apresentação:** o Kit guarda a precisão disponível no cálculo e formata a exibição final. Em empate exato, `1,225` e `1,235` a duas casas viram `1,22` e `1,24`: mantém-se o último dígito par.

**Quando importar de novo?** Quando precisar reproduzir o tratamento ou usar uma revisão dos CSVs. Se estiver trabalhando com a versão já conferida para a Jornada, selecione-a e analise diretamente. As regras T01–T12 estão descritas na seção **Importação e tratamento** do Manual completo.

## 4. Frequências, classes e cruzamentos

### Frequência simples

Conta quantas unidades têm cada valor ou categoria. Considere 20 veículos: 8 automóveis, 7 motocicletas e 5 caminhões.

| Categoria | fi | fri | Fi | Fri |
|---|---:|---:|---:|---:|
| Automóvel | 8 | 40% | 8 | 40% |
| Motocicleta | 7 | 35% | 15 | 75% |
| Caminhão | 5 | 25% | 20 | 100% |

- **`fi` — frequência absoluta:** contagem da categoria; 8 automóveis.
- **`fri_%` — frequência relativa:** `fi ÷ total × 100`; `8 ÷ 20 × 100 = 40%`.
- **`Fi` — frequência acumulada:** soma das contagens até a linha atual.
- **`Fri_%` — frequência relativa acumulada:** `Fi ÷ total × 100`.

Em categorias nominais, o acumulado só faz sentido em relação à ordem exibida. Em intervalos de idade, ele responde naturalmente a “quantos estavam até esse intervalo?”. Na frequência simples, o Kit inclui `(ausente)` no total se houver nulos.

### Distribuição por classes

Agrupa números em intervalos para reduzir uma lista longa a uma distribuição legível. Em `[20, 30)`, entram 20 e os valores abaixo de 30; 30 entra na classe seguinte. A última classe do Kit inclui seu limite superior.

Você pode informar a **quantidade de classes** ou a **largura**. Quando ambos ficam vazios, o painel e o MCP usam por padrão a regra da Aula 4 (√n arredondado ao inteiro mais próximo); Sturges continua disponível. O **ponto médio** é a média dos limites da classe. Frequência relativa por classe usa apenas os valores válidos. Com larguras diferentes, o histograma usa a **densidade**: a altura é a frequência relativa dividida pela largura, para que a **área** represente a proporção.

### Tabulação cruzada

Conta ocorrências conjuntas de duas categorias. Imagine 100 sinistros: 40 em pista simples, 60 em pista dupla e 25 com chuva. Dos 40 em pista simples, 10 ocorreram com chuva.

| Modo | Pergunta respondida para a mesma célula | Cálculo |
|---|---|---:|
| Absoluto | Quantos sinistros em pista simples com chuva? | 10 |
| % da linha (pista) | Entre os de pista simples, qual percentual ocorreu com chuva? | 10 ÷ 40 = 25% |
| % da coluna (chuva) | Entre os sinistros com chuva, qual percentual foi em pista simples? | 10 ÷ 25 = 40% |
| % do total | Entre todos os sinistros, qual percentual reuniu as duas condições? | 10 ÷ 100 = 10% |

As **margens** são as contagens totais de cada linha e coluna. Observar associação entre pista e chuva nesse recorte não demonstra que uma característica causou a outra.

## 5. Resumo, extremos, séries e dispersão

| Medida | O que responde | Como interpretar |
|---|---|---|
| Média | Qual é o valor médio por unidade válida? | Soma dividida pelo número válido. Pode ser puxada por valores distantes do centro. |
| Mediana | Onde está o meio dos valores ordenados? | É o valor central; com dois centrais, use a média dos dois. Resiste mais a extremos. |
| Moda | Qual valor aparece mais vezes? | Pode haver empate entre valores mais frequentes. |
| Quartis | Onde estão os cortes de aproximadamente 25%, 50% e 75%? | Q2 é a mediana. Q1 e Q3 delimitam a metade central; há interpolação no Kit. |
| Percentis | Qual valor marca uma posição percentual? | P90 é o corte abaixo ou no qual se situa aproximadamente 90% da distribuição, considerando empates e interpolação. |
| Amplitude | Qual é a distância entre mínimo e máximo? | `máximo − mínimo`; depende muito dos extremos. |
| Variância | Quanto os valores se afastam da média, ao quadrado? | Populacional divide por `n`; amostral por `n−1`, quando aplicável. A unidade fica ao quadrado. |
| Desvio-padrão | Qual é a dispersão em torno da média na unidade original? | É a raiz quadrada da variância; para idade, o resultado volta a anos. |
| Coeficiente de variação (CV) | Qual é o tamanho do desvio em relação à média? | `100 × desvio populacional ÷ média`; use em escala de razão quando a média torna a comparação significativa. |
| Intervalo interquartil (IQR) | Qual é a largura da metade central? | `Q3 − Q1`. Também define as cercas de Tukey. |
| Assimetria | Qual cauda se estende mais? | Positiva indica cauda à direita; negativa, à esquerda. Um valor próximo de zero, sozinho, não prova simetria. |
| Outlier | Qual valor fica fora das cercas de Tukey? | Abaixo de `Q1 − 1,5 × IQR` ou acima de `Q3 + 1,5 × IQR`. O Kit também registra extremos além de `3 × IQR`. |

**Exemplo didático:** em `10, 12, 12, 14, 52`, a média é 20, a mediana é 12 e a moda é 12. A amplitude é 42. O valor 52 eleva a média sem alterar a mediana; vale comparar as duas e investigar o contexto antes de excluir qualquer registro.

- **Série temporal:** agrupa uma medida por período. Use **ano-mês** para manter janeiro de 2024 separado de janeiro de 2025. Use **mês** para reunir os janeiros de todos os anos selecionados e comparar padrões mensais.
- **Dispersão:** cada ponto representa duas medidas válidas na mesma unidade. **Pearson** descreve associação linear; **Spearman** usa posições ordenadas e descreve associação monotônica. Ambos variam de −1 a 1 quando definidos. O número de pares usados no cálculo pode ser maior que o de pontos exibidos.
- **Contagem simples:** responde “quantos?” no recorte. Para “quantas pessoas?”, escolha pessoa; para “quantos sinistros?”, escolha ocorrência.

## 6. Gráficos: o que cada um mostra

| Gráfico | Quando usar | O que conferir |
|---|---|---|
| Barras | Comparar categorias ou contagens discretas. | Comprimento da barra representa o valor. Compare unidades e recortes iguais. |
| Setores | Mostrar partes de um único todo com poucas categorias nominais. | Os setores devem representar partes disjuntas da mesma base. Para diferenças pequenas, prefira barras. |
| Histograma | Ver a distribuição de valores quantitativos por intervalo. | As barras representam intervalos contíguos; em classes desiguais, leia a área pela densidade. |
| Boxplot | Comparar centro, dispersão e possíveis extremos. | A caixa vai de Q1 a Q3 e a linha interna é a mediana. Leia cercas, valores e extremos na tabela do resumo; a figura exportada pode não desenhar cada extremo. |
| Linhas | Acompanhar uma medida em ordem temporal. | Confira se o eixo é mês, ano-mês, trimestre ou ano. Série descritiva não é projeção. |
| Dispersão | Ver padrão entre duas variáveis numéricas. | Confira os eixos, os pares ausentes, a amostra exibida e os coeficientes. |
| Mapa de calor | Comparar células de um cruzamento. | Leia a legenda e confira se a cor representa contagem ou percentuais por linha, coluna ou total. |
| Mapa por UF | Ver a distribuição territorial dos registros. | Cores mais fortes indicam valores maiores no recorte, não necessariamente maior risco sem denominador de exposição. |

No painel, escolha o resultado salvo. **Atualizar recorte** acrescenta filtros à configuração da análise; **Baixar PNG** exporta o gráfico escolhido. Para remover ou trocar um filtro original, volte à Biblioteca e recalcule.

## 7. Validação e evidências: da tabela à conclusão

O **checklist 0/7** começa sem marcações: não é uma nota nem um erro. Marque os itens depois da revisão. As checagens do sistema ajudam a encontrar divergências, mas somente a equipe pode verificar se a resposta faz sentido no contexto do desafio.

1. **Procedimento:** média de idade faz sentido; média de códigos BR não.
2. **Unidade:** “pessoas com óbito” e “sinistros que tiveram óbito” respondem perguntas diferentes.
3. **Ausentes e extremos:** declare quantos ficaram de fora do cálculo e por quê; um extremo válido pode permanecer.
4. **Duplicação:** verifique se as repetições do CSV multiplicariam a entidade ou o indicador.
5. **Cálculos:** some as contagens e confira denominadores, totais e unidade dos percentuais.
6. **Arredondamento:** conserve a precisão nas etapas e arredonde ao exibir.
7. **Conclusão:** dê a resposta para o recorte e descreva a limitação relevante; não generalize para anos, regiões ou populações que não foram analisados.

**SQL** é a consulta executada; **parâmetros** são os valores passados à consulta, como `CE`; **CSV** é a tabela que pode ser aberta em planilha; **JSON** guarda o contexto e os metadados. **Publicar evidência** junta esses elementos. **Reproduzir** é executar de novo contra a fonte registrada e conferir se a saída corresponde. Reproduzir um número não significa validar por si só a interpretação.

## 8. Relatório, apresentação e assistente

| Campo | O que escrever |
|---|---|
| Enunciado | A pergunta do desafio, com as condições dadas pelo professor. |
| Resposta sintética | O principal resultado, com unidade, recorte e denominador. |
| Justificativa estatística | Por que esse procedimento responde à pergunta e é adequado à escala e à unidade. |
| Conclusão | O que o resultado permite afirmar. |
| Limitações | O que a base deixa de fora, dados ausentes ou cuidados na interpretação. |
| Evidência vinculada | A análise publicada que sustenta a resposta. |
| Divisão de papéis | Quem coordena o tempo, trata dados, valida a análise e conduz o painel ou o pitch. |

**Exemplo real da base tratada:** em 2025, no Ceará, o recorte tem 3.282 pessoas; 2.900 têm idade válida e 382 não têm valor válido para o resumo. **Resposta:** média de 39,38 anos entre as pessoas com idade válida. **Justificativa:** idade é quantitativa e a média resume os valores válidos. **Limitação:** o resultado não descreve a idade das pessoas sem informação nem todos os sinistros do Ceará. No pitch, apresente a pergunta, o método, o gráfico, o resultado e essa ressalva.

O **Assistente local** transforma perguntas simples em um plano por regras de texto. O **DeepSeek**, quando configurado, propõe um plano ou pede esclarecimento. Revise a unidade e o recorte antes de executar; a base e o DuckDB sustentam o resultado. O comentário opcional do DeepSeek é uma leitura qualitativa, distinta da evidência.
