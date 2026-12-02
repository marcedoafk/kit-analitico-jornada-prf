# Manual do Kit Analítico da Jornada PRF

O Kit é uma aplicação local de estatística descritiva para os registros de sinistros da Polícia Rodoviária Federal (PRF), de **2017 a 2025**. Ele ajuda a transformar uma pergunta da Jornada em uma análise, um gráfico e um relatório-resposta com evidências reproduzíveis.

O manual cobre os seis componentes da seção 3.3 da AVP2. O Explorador SQL, os mapas por UF e o DeepSeek são recursos complementares. Os seis módulos funcionam sem internet depois que as dependências e os dados estão disponíveis.

## 1. Instalação e inicialização

Execute os comandos a partir da pasta `kit-analitico/`. A combinação verificada é Python **3.12**, Streamlit **1.67**, DuckDB **2.0**, Polars **1.44**, Plotly **6.9** e Matplotlib **3.11**.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt 'streamlit==1.67.0'
.venv/bin/python -m streamlit run app.py --server.address 127.0.0.1 --server.port 8501
```

Abra [http://127.0.0.1:8501](http://127.0.0.1:8501). Se já houver uma instância, use a janela existente ou escolha outra porta. Encerre a instância iniciada no terminal com `Ctrl+C`.

### Arquivos esperados

| Caminho relativo ao Kit | Uso |
|---|---|
| `../dados/acidentes_todas_causas_tipos/` | CSVs `acidentesAAAA_todas_causas_tipos.csv`, de 2017 a 2025. |
| `../base_tratada/base_tratada.parquet` | Tratamento original da Jornada; é a fonte padrão quando disponível. |
| `../base_tratada/regras_tratamento.csv` e `sinalizadores.csv` | Regras e ocorrências sinalizadas na execução original. |
| `../atividade2/` | Rotina original e referências locais para refazer o tratamento completo T01–T12. |
| `parquet/todas_causas_tipos/` | Depósito anual de importações simples. Usado na derivação parcial se não houver base tratada. |
| `dados/geo/uf_brasil.geojson` | Geometria do mapa complementar por UF. |
| `resultados/` | Versões de importação, evidências, desafios, equipe e relatórios. |

É possível abrir o Kit com a base tratada existente sem manter os CSVs ao lado. Para **refazer** o tratamento, são necessários os CSVs dos anos escolhidos e a rotina em `../atividade2/`. A instalação de dependências pode exigir internet; a execução local com os arquivos prontos não exige.

### Configuração

| Variável | Padrão | Efeito |
|---|---|---|
| `KIT_TRATADO` | `../base_tratada/base_tratada.parquet` | Altera o caminho da fonte tratada considerada original pelo Kit. |
| `KIT_DEPOSITO` | `parquet/` | Altera onde a CLI importa os Parquets anuais da camada bruta. |
| `KIT_RESULTADOS` | `resultados/` | Altera a pasta de saída e o local em que o Kit procura versões e evidências. |
| `KIT_GEO` | `dados/geo/uf_brasil.geojson` | Altera o GeoJSON usado no mapa por UF. |
| `DEEPSEEK_API_KEY` | Sem chave | Habilita o modo DeepSeek. |
| `DEEPSEEK_MODEL` | `deepseek-flash` | Seleciona o modelo na API oficial. |

Defina as variáveis antes de iniciar o processo. Quando usar caminhos alternativos, prefira caminhos absolutos. Preserve a pasta de resultados e os Parquets correspondentes se precisar reproduzir uma evidência em outro computador.

## 2. Fluxo recomendado para a Jornada

1. **Cadastre o desafio** em **Relatório e apresentação**, com o enunciado e um responsável.
2. **Defina o que será contado:** ocorrência, pessoa, veículo ou combinação de ocorrência, causa e tipo. Confira os campos no **Catálogo**.
3. **Configure a análise** na **Biblioteca estatística**, selecionando período, variável, filtros e procedimento. Registre o denominador usado.
4. **Escolha o gráfico** no **Painel de visualização** e confira se ele responde à pergunta com as mesmas unidades da tabela.
5. **Revise** o resultado no **Validador estatístico**. Preencha o checklist apenas depois de conferir cada item.
6. **Publique a evidência** na análise, volte ao cadastro do desafio e vincule a pasta publicada. Escreva a resposta, a justificativa, a conclusão e as limitações.
7. **Gere o relatório-resposta** e baixe o PDF e o pacote ZIP. Abra o PDF e o gráfico que serão apresentados antes do pitch.

### Exemplo conferido: idade no Ceará, em 2025

Pergunta: *Qual foi a idade média dos envolvidos em sinistros registrados pela PRF no Ceará em 2025?*

Em **Anos na análise**, deixe apenas `2025`. Na **Biblioteca estatística**, escolha **pessoa → Resumo → Idade**, aplique `UF = CE` e clique em **Calcular**. Na base tratada original, o resultado é:

| Indicador | Resultado |
|---|---:|
| Pessoas no recorte | 3.282 |
| Idades válidas usadas no cálculo | 2.900 |
| Idades ausentes | 382 |
| Média (duas casas) | 39,38 anos |
| Mediana | 38 anos |

A conclusão deve identificar o denominador: *Entre os envolvidos com idade informada, a média foi de 39,38 anos; 382 pessoas do recorte não tinham idade válida para o cálculo.* O resultado descreve os registros analisados, não todos os sinistros do estado.

## 3. Os seis módulos

### 3.1 Catálogo de dados

Escolha a **Versão da base** e os **Anos na análise** na barra lateral. O catálogo exibe volumetria anual em cinco níveis: linhas de origem, ocorrências, pessoas, veículos e ocorrência × causa × tipo.

A tabela de variáveis apresenta tipo, escala, domínio, unidade, quantidade e percentual de ausentes e tratamento. A volumetria é anual; a completude é calculada para o conjunto de anos selecionado. Consulte o [dicionário das 53 entradas do Kit](dicionario-de-dados.md) para distinguir os 37 campos originais dos campos de controle e derivados.

### 3.2 Importação e tratamento

1. Confira a pasta dos CSVs exibida na aba. Os arquivos locais da PRF usam `;` e codificação Latin-1. A rotina confere o cabeçalho esperado.
2. Em **Anos para tratar**, selecione os arquivos disponíveis e clique em **Importar e tratar**.
3. Selecione a nova **Versão da base** na barra lateral. O recorte da versão passa a listar apenas seus anos disponíveis.
4. Confira o diagnóstico de importação e baixe o manifesto e os sinalizadores, se necessário.

Cada execução concluída grava em `resultados/importacoes/<versão>/`: `base_tratada.parquet`, `regras_tratamento.csv`, `sinalizadores.csv`, `diagnostico.csv` e `manifesto.json`. O diagnóstico separa duplicatas exatas de linhas repetidas legítimas pela relação entre pessoa, causa e tipo. O manifesto registra anos, hashes de entrada, rotina e produtos, horário e versão do DuckDB. O Kit gera uma nova versão e mantém os arquivos originais.

**Resumo das regras da Jornada:**

| Regra | Efeito |
|---|---|
| T01 | Normaliza códigos de ausência para `NULL` nos campos tratados. |
| T02 | Trata idade `-1` como ausente; sinaliza e exclui do valor analítico outras idades negativas e acima de 110; preserva idade zero. |
| T03 | Trata ano de fabricação zero, anterior a 1950 ou posterior ao sinistro como ausente e sinaliza. |
| T04 | Converte vírgula decimal em `km`, trata zero como ausente e sinaliza quilometragem acima da referência SNV/DNIT. |
| T05 | Padroniza e testa coordenadas; recupera só as correções previstas pela regra e torna ausentes as não recuperáveis. |
| T06 | Sinaliza condutor com menos de 14 anos em veículo motorizado. |
| T07 | Registra inconsistências como sinalizadores sem decidir automaticamente qual dado está correto. |
| T08 | Harmoniza grafias e categorias equivalentes de causa e tipo; mantém diferenças que não têm equivalência estável. |
| T09 | Converte identificadores à representação numérica usada nas chaves de análise. |
| T10 | Limpa duplicações de modelo no campo de marca e deriva fabricante padronizado. |
| T11 | Ordena os termos do traçado e normaliza espaços em municípios. |
| T12 | Mantém **Camioneta** e **Caminhonete** como categorias distintas. |

O comando `jornada.py importar` é outro fluxo: converte CSV em Parquet anual e grava um manifesto no depósito, **sem executar o tratamento completo T01–T12**. Sem nenhuma base tratada disponível, as vistas derivam uma camada analítica parcial desses Parquets; compare resultados somente depois de identificar a fonte.

### 3.3 Biblioteca estatística

Escolha a unidade, o procedimento e as variáveis. Use **Filtrar por** para restringir o universo. **Separar por grupo** gera um resultado por grupo selecionado (até oito), preservando um denominador por resultado. Use **Resultado calculado** para alternar entre eles.

| Template | Quando usar | Saída e parâmetros |
|---|---|---|
| Frequência simples | Categorias ou valores discretos com poucos níveis. | `fi`, `fri_%`, `Fi`, `Fri_%` e total. A ordem padrão é por frequência; em categorias sem ordem intrínseca, o acumulado acompanha apenas a ordem exibida. |
| Distribuição por classes | Variável quantitativa com amplitude relevante. | Informe número de classes **ou** largura, ou deixe ambos vazios para a regra automática selecionada (Aula 4 ou Sturges). Mostra limites, pontos médios, frequências e densidades. |
| Tabulação cruzada | Comparar duas variáveis categóricas distintas. | Frequências absolutas ou percentuais por linha, coluna ou total. As margens mostram contagens. |
| Resumo | Descrever posição, dispersão, assimetria, ausentes e extremos. | Média, mediana, moda, quartis, P10/P90, amplitude, variância, desvio-padrão, CV quando aplicável, IQR e cercas de Tukey. |
| Série temporal | Descrever variação ao longo do tempo. | `ano_mes` mantém a sequência mensal entre anos. `mes` e `trimestre` juntam os mesmos meses ou trimestres do recorte. |
| Dispersão e correlação | Avaliar associação entre duas variáveis quantitativas. | Pares válidos, Pearson e Spearman. A nuvem pode mostrar uma amostra determinística de pontos; os coeficientes usam os pares válidos. |
| Contagem simples | Responder “quantos” em uma unidade de observação. | Número de unidades no recorte. |

O **Explorador de dados e SQL** fica nesta aba como complemento. Use-o para inspecionar colunas, agrupar contagens, somas ou médias e consultar as vistas analíticas com `SELECT`/`WITH`. A prévia limita as linhas transferidas ao navegador. Para uma resposta da Jornada, prefira os templates: eles já registram método, filtros e limitações para publicação.

### 3.4 Painel de visualização

Escolha uma análise calculada. O painel oferece os formatos compatíveis: barras para frequências, setores para poucas categorias nominais, histograma para classes, boxplot para resumo, dispersão para dois eixos quantitativos, linhas para séries, mapa de calor para cruzamentos e mapa por UF como complemento.

Em **Aplicar outro recorte a este template**, os novos filtros se somam aos filtros da análise original, enquanto os anos vêm da barra lateral. Se a intenção for *substituir* um filtro original, recalcule na Biblioteca. Use **Baixar PNG** para exportar o gráfico selecionado no painel.

### 3.5 Validador estatístico

Escolha a análise. As verificações automáticas sinalizam achados como **informação**, **atenção** ou **bloqueio**. A validação da fonte também exibe cobertura temporal, volumes por unidade e inconsistências estruturais. Um cálculo executado ou uma evidência reexecutada não verifica automaticamente a interpretação.

| Item do checklist | O que conferir |
|---|---|
| Procedimento adequado | A técnica é compatível com a pergunta e a escala da variável. |
| Unidade correta | Está claro se o número se refere a sinistros, pessoas, veículos ou combinações de causa e tipo. |
| Ausentes e extremos | O denominador está explícito e sinais de erro cadastral foram separados dos outliers estatísticos. |
| Ausência de duplicação | Uma ocorrência repetida em várias linhas não multiplicou o indicador. |
| Cálculos e denominadores | Frequências somam ao total esperado; percentuais usam o denominador da linha, coluna ou universo correto. |
| Arredondamento final | Resultados intermediários ficaram com a precisão de cálculo. |
| Conclusões e limitações | A afirmação responde ao desafio e não extrapola a cobertura dos registros. |

O checklist fica associado ao resultado da sessão. **Publique após marcá-lo** para incluir o estado na evidência. Se revisar o checklist depois, publique novamente e vincule a nova evidência ao desafio.

### 3.6 Relatório e apresentação

Cadastre ou edite cada desafio com título, enunciado, responsável, resposta sintética, justificativa, conclusão e limitações. Selecione as evidências já publicadas. Os desafios e a divisão de papéis são gravados localmente, respectivamente em `resultados/desafios/` e `resultados/equipe.json`.

O roteiro proposto soma dez minutos:

| Tempo | Bloco |
|---|---|
| 1 min | Apresentar a pergunta e sua relevância. |
| 2 min | Explicar dados, recorte, unidade, tratamento e método. |
| 4 min | Mostrar resultados e evidências. |
| 2 min | Expor limitações e o alcance da resposta. |
| 1 min | Retomar a conclusão e indicar onde conferir a evidência. |

Na exportação, selecione os **Desafios incluídos** e, se preciso, análises adicionais da sessão. O Kit entrega `relatorio.pdf`, `relatorio.json`, `protocolo_apresentacao.md`, CSVs, PNGs quando disponíveis e cópias das evidências vinculadas. O ZIP reúne os arquivos gerados. O PDF limita a quantidade de linhas exibidas por tabela; o CSV mantém a tabela completa. Uma seção que ainda não tem evidência pode ser exportada como rascunho, mas a equipe deve completar o vínculo antes da entrega.

## 4. Unidade de observação e convenções estatísticas

| Vista | Chave | Uso típico |
|---|---|---|
| `linhas` | `(ano, linha)` | Rastrear a origem; contém repetições legítimas. |
| `ocorrencias` | `(ano, id_num)` | Contagens de sinistros; possui totais distintos de pessoas e veículos por sinistro. |
| `pessoas` | `(ano, pesid_num)` | Idade, sexo, estado físico e indicadores por pessoa. |
| `veiculos` | `(ano, id_veiculo_num)` | Tipo, marca, ano de fabricação e idade do veículo. |
| `causas` | `(ano, id_num, causa_harmonizada, tipo_harmonizado)` | Frequência das combinações; um sinistro pode contribuir para mais de uma. |

Na base tratada original de **2025**, há **5.210 sinistros com pelo menos um óbito** e **6.043 pessoas com óbito**. Use `mortos_n >= 1` na unidade **ocorrência** para a primeira pergunta e `mortos = 1` na unidade **pessoa** para a segunda. Somar `mortos` na vista `linhas` conta repetições.

Um filtro de relação 1:N usa `EXISTS`: filtrar ocorrências por uma característica pessoal seleciona cada sinistro em que **existe** uma pessoa com essa característica. A contagem continua sendo de ocorrências.

- **Denominadores:** frequência relativa simples = `100 × fi / total` e inclui a categoria `(ausente)` quando presente. Em classes, `total` é a quantidade de valores válidos. Na tabulação, a mesma célula pode usar como base o total da linha, o total da coluna ou o total geral.
- **Classes:** intervalos `[a, b)`, com a última classe fechada à direita. Se as classes têm larguras diferentes, o histograma usa densidade de frequência relativa para que a área seja proporcional à frequência.
- **Dispersão:** variância populacional divide por `n`, e a amostral divide por `n−1` quando aplicável. O desvio-padrão é a raiz da variância. `CV = 100 × desvio-padrão populacional / média` é exibido para escalas de razão quando a média é diferente de zero.
- **Posição e forma:** quartis e percentis por interpolação linear. O intervalo interquartil é `Q3 − Q1`. A média e a mediana analisam valores válidos; o resumo conta os ausentes separadamente.
- **Outliers:** as cercas de Tukey são `Q1 − 1,5 × IQR` e `Q3 + 1,5 × IQR`; o Kit também indica extremos além de `3 × IQR`. Essa classificação não exclui automaticamente observações.
- **Tempo e distância:** resumos de `horario` usam minutos desde meia-noite; cuidado com recortes que atravessam essa fronteira. `km` é posição na rodovia, não volume de tráfego nem distância percorrida.
- **Arredondamento:** a apresentação usa a ABNT NBR 5891:2014: empate exato em cinco fica no último dígito par. A interface e o PDF formatam a leitura; consultas e CSVs preservam a precisão disponível.
- **Alcance:** associação não implica causalidade. A base não fornece exposição ao tráfego para converter contagens em taxas de risco, e as séries não projetam valores futuros.

## 5. Evidência e reprodução

**Baixar CSV/PNG** exporta a tabela ou figura. **Publicar evidência** cria uma pasta indexada em `resultados/` com os insumos para conferência:

| Arquivo | Conteúdo |
|---|---|
| `resultado.csv` | Tabela do template, com a precisão disponível. |
| `consulta.sql` e `parametros.json` | Consulta principal e valores vinculados. |
| `consulta.csv` | Saída bruta do SQL, comparada na reexecução. |
| `evidencia.json` | Método, fonte, anos, notas, limitações, consultas auxiliares, hashes e versões; checklist quando registrado. |
| CSVs auxiliares | Saídas complementares, como moda, Pearson e Spearman, conforme o template. |
| `grafico.png` ou `grafico.log` | Gráfico quando gerado; se houver falha de renderização, o registro indica o motivo. |

```sh
.venv/bin/python jornada.py listar
.venv/bin/python jornada.py verificar 'resultados/<pasta-da-evidencia>'
```

O verificador confere os hashes registrados, abre a fonte local da análise e compara os resultados reexecutados. Apenas valores de ponto flutuante admitem tolerância relativa e absoluta de `10⁻¹²`. Divergência retorna `ok: false` e código de saída `1`. Evidências legadas podem não conter hashes ou consultas auxiliares. A conferência prova a reprodução do cálculo registrado; não prova que uma conclusão escrita é adequada.

## 6. Linha de comando

```sh
.venv/bin/python jornada.py --help
.venv/bin/python jornada.py catalogo --anos 2025
.venv/bin/python jornada.py validar --anos 2025
.venv/bin/python jornada.py resumo idade --unidade pessoa --anos 2025 --filtro 'uf:=:CE' --publicar
.venv/bin/python jornada.py classes idade --unidade pessoa --anos 2025 --k 8
.venv/bin/python jornada.py frequencia uf --unidade ocorrencia --anos 2025
.venv/bin/python jornada.py cruzamento sexo estado_fisico --unidade pessoa --anos 2025 --normalizacao coluna
.venv/bin/python jornada.py serie --periodo ano_mes --unidade ocorrencia --anos 2024 2025
.venv/bin/python jornada.py dispersao idade km --unidade pessoa --anos 2025
.venv/bin/python jornada.py contagem --unidade ocorrencia --anos 2025 --filtro 'mortos_n:>=:1'
```

Os comandos estatísticos aceitam filtros repetidos, `--saida <pasta>` para gravar `resultado.csv` e `--publicar` para armazenar a evidência. Filtros usam `campo:operador:valor` ou `campo:valor` para igualdade. Exemplos: `'uf:in:CE|PR'`, `'idade:entre:18..29'`, `'idade:nulo:'`. Operadores disponíveis: `=`, `!=`, `>`, `>=`, `<`, `<=`, `in`, `nao_in`, `entre`, `nulo`, `nao_nulo`, `contem` e `comeca`.

Para um relatório pela CLI, salve um JSON no formato abaixo e rode `.venv/bin/python jornada.py relatorio --config relatorio.json`. Esse comando recalcula as seções descritas no JSON. O cadastro persistente de desafios e papéis é usado pela interface.

```json
{
  "titulo": "Jornada PRF — Ceará",
  "autor": "Equipe",
  "anos": [2025],
  "secoes": [
    {
      "titulo": "Idade dos envolvidos",
      "pergunta": "Qual foi a idade média dos envolvidos no Ceará?",
      "procedimento": "resumo",
      "campo": "idade",
      "unidade": "pessoa",
      "filtros": ["uf:=:CE"]
    }
  ]
}
```

## 7. DeepSeek opcional

No macOS com zsh, carregue a chave na sessão sem digitá-la diretamente num comando que fica no histórico:

```zsh
read -rs 'DEEPSEEK_API_KEY?Chave DeepSeek: '
export DEEPSEEK_API_KEY
.venv/bin/python -m streamlit run app.py --server.address 127.0.0.1 --server.port 8501
```

Em **Biblioteca estatística → Complemento · Assistente de análise**, escolha **DeepSeek** e clique em **Propor plano com DeepSeek**. O provedor recebe o enunciado, o catálogo e os anos disponíveis e selecionados. O Kit valida os campos, o período e os filtros propostos. Revise o plano e só então clique em **Executar plano**: o DuckDB produz os valores e o Kit gera o SQL.

O comentário qualitativo é uma chamada separada e usa a conclusão local e as limitações. O Kit não envia linhas individuais da PRF nessas chamadas. Em caso de erro de API, limite de uso, credencial ausente ou falta de internet, selecione **Local**. Na CLI, `assistente --deepseek "pergunta"` imprime uma proposta para revisão; `assistente "pergunta"` usa o planejador local e executa a análise.

## 8. Manutenção e limitações

| Arquivo | Responsabilidade |
|---|---|
| [`app.py`](../app.py) e [`jornada.py`](../jornada.py) | Interface e linha de comando. |
| [`config.py`](../kit/config.py), [`dados.py`](../kit/dados.py) e [`dicionario.py`](../kit/dicionario.py) | Fontes, versões, vistas, filtros e metadados das variáveis. |
| [`missao.py`](../kit/missao.py) | Executa o tratamento original em pasta isolada e publica uma nova versão. |
| [`estatistica.py`](../kit/estatistica.py), [`modelo.py`](../kit/modelo.py) e [`validacao.py`](../kit/validacao.py) | Templates, resultados e checagens. |
| [`graficos.py`](../kit/graficos.py), [`evidencia.py`](../kit/evidencia.py), [`relatorios.py`](../kit/relatorios.py) e [`apresentacao.py`](../kit/apresentacao.py) | Gráficos, artefatos, relatório, checklist e protocolo. |
| [`assistente.py`](../kit/assistente.py) e [`deepseek.py`](../kit/deepseek.py) | Planejamento local e proposta opcional por API. |
| [Linguagem visual](visual-language.md) | Tema, espaçamento e estados da interface. |

```sh
.venv/bin/python -m unittest discover -s tests -v
```

Os testes cobrem granularidade, estatística, gráficos, arredondamento, publicação e verificação de evidências, além do contrato do assistente. A base principal de testes é sintética. Para uma checagem de campo, execute o exemplo do Ceará na base tratada real e reproduza a evidência publicada.

### Problemas comuns

| Sintoma | Ação |
|---|---|
| Nenhuma base ativa | Confira `KIT_TRATADO`, o depósito local ou importe os CSVs pela aba de tratamento. |
| Ano não aparece | Confira a **Versão da base**. Uma versão gerada com parte dos anos não cobre os demais. |
| Resultado inesperadamente vazio | Revise o período, a unidade, o domínio dos filtros e se há valores válidos. |
| Indicador inflado | Confirme que a unidade é a entidade desejada e que a consulta não soma indicadores em `linhas`. |
| Gráfico ou relatório não corresponde ao recorte | Confira os anos e filtros do resultado salvo; mudar a barra lateral não altera análises antigas. |
| Evidência deixou de reproduzir | Compare o manifesto, a versão da base, o código e os arquivos originais. Não substitua o Parquet por uma revisão sem registrar a mudança. |
| Sumiram análises após fechar a aba | O histórico de análises é da sessão. Evidências publicadas, desafios, equipe e relatórios são persistidos em disco. |

### Referências

- **AVP2 — Como funciona: Jornada de Dados e Prova**, Prof. Sávio de Brito Fontenele, seção 3.3, p. 2.
- [Dados Abertos da PRF — Sinistros](https://www.gov.br/prf/pt-br/acesso-a-informacao/dados-abertos/dados-abertos-acidentes).
- [Dicionários de dados da PRF](https://www.gov.br/prf/pt-br/acesso-a-informacao/dados-abertos/dicionario-acidentes).
- [Anuário PRF 2025](https://www.gov.br/prf/pt-br/acesso-a-informacao/dados-abertos/diest-arquivos/anuario-2025_final.html/@@display-file/file).
- ABNT NBR 5891:2014 — regras de arredondamento na numeração decimal.
