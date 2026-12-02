# Kit Analítico da Jornada PRF

Aplicação local para analisar os registros de sinistros da PRF de 2017 a 2025. O Kit organiza o trabalho da Jornada desde a importação dos dados até o relatório-resposta, com tabelas, gráficos e consultas que podem ser reexecutadas.

## Acesso por MCP (opcional)

**ChatGPT e Claude na web:** cadastre `https://kit-jornada-prf.duckdns.org/mcp` como conector MCP personalizado, selecione OAuth e autorize com uma conta liberada pela equipe. Para testar, peça: “Use `prf_aulas` para listar as aulas disponíveis”. O acesso ao repositório não concede acesso ao conector.

Para usar o Kit em um cliente de IA, instale `requirements-mcp.txt` no ambiente do projeto: `uv pip install --python .venv/bin/python -r requirements-mcp.txt` (ou `.venv/bin/python -m pip install -r requirements-mcp.txt`). O cliente inicia o servidor por **stdio**; não é preciso abrir o Streamlit nem configurar o DeepSeek.

Em clientes que usam `mcpServers`, substitua `/caminho/kit-analitico` pelo caminho absoluto da sua cópia:

```json
{
  "mcpServers": {
    "jornada-prf": {
      "command": "/caminho/kit-analitico/.venv/bin/python",
      "args": ["/caminho/kit-analitico/servidor_mcp.py"]
    }
  }
}
```

No Windows, use `.venv/Scripts/python.exe`. As ferramentas `prf_fontes`, `prf_catalogo` e `prf_analisar` consultam as bases disponíveis, descrevem variáveis e executam os cálculos locais. O guia do Kit está em `jornada://documentacao/conceitos`.

Exemplo de pedido: **“Usando o Kit PRF, resuma a idade das pessoas envolvidas no Ceará em 2025. Informe a média e quantas idades estavam ausentes.”**

Para consultar o material da disciplina, use `prf_aulas`: sem parâmetros lista o acervo; com `busca` encontra trechos; com `aula` e `pagina` lê uma página. Exemplo: **“Compare a regra de classes do Kit com a Aula 4 e cite a página.”** Os [métodos das aulas e do Kit](docs/metodos-das-aulas.md) também estão em `jornada://documentacao/metodos`. Para usar o acervo em outra máquina, instale o Poppler (`pdftotext`) e defina `KIT_AULAS` como a pasta que contém os diretórios originais `UA3…`, `UA4…` e `UA5…`.

## Começar

Na primeira instalação, baixe `base_tratada.parquet` (recorte de treino de **2025**) em [Releases](https://github.com/marcedoafk/kit-analitico-jornada-prf/releases) e coloque-o em `../base_tratada/base_tratada.parquet`, relativo à pasta deste README. Também é possível apontar `KIT_TRATADO` para o caminho do arquivo baixado. Para estudar e executar os cálculos com essa base pronta, não é preciso baixar os CSVs originais.

Na pasta `kit-analitico/`, se o ambiente `.venv` ainda não existir:

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt 'streamlit==1.67.0'
```

Inicie o Kit e acesse [http://127.0.0.1:8501](http://127.0.0.1:8501):

```sh
.venv/bin/python -m streamlit run app.py --server.address 127.0.0.1 --server.port 8501
```

O Kit usa `../base_tratada/base_tratada.parquet` se estiver disponível. Para refazer o tratamento, use a aba **Importação e tratamento** com os CSVs locais e a rotina da Missão 3. Todos os módulos funcionam offline depois da instalação; somente o DeepSeek opcional precisa de internet.

## Os seis módulos

| Módulo | Uso |
|---|---|
| **Catálogo de dados** | Consultar variáveis, escalas, domínios, volumetria e ausências. |
| **Importação e tratamento** | Aplicar as regras T01–T12 e guardar uma versão verificável da base. |
| **Biblioteca estatística** | Calcular frequências, cruzamentos, medidas descritivas e outras análises por recorte. |
| **Painel de visualização** | Escolher o gráfico compatível, aplicar outro recorte e exportar PNG. |
| **Validador estatístico** | Conferir resultados, denominadores, alertas e checklist de sete itens. |
| **Relatório e apresentação** | Organizar desafios, evidências, papéis e pitch de dez minutos; exportar o relatório-resposta. |

## Documentação

No Kit, abra **Documentação** na barra lateral para consultar os documentos sem sair da análise.

- **[Manual completo](docs/kit-analitico.md)** — instalação, passo a passo da Jornada, métodos estatísticos, CLI, configuração do DeepSeek, evidências e solução de problemas.
- **[Entenda cada parte do Kit](docs/conceitos.md)** — explicações detalhadas, exemplos numéricos e orientações para interpretar cada análise.
- **[Dicionário de dados](docs/dicionario-de-dados.md)** — 37 campos originais e 16 campos adicionais, com tipos, escalas, unidades e domínios.
- **[Linguagem visual](docs/visual-language.md)** — tema e convenções da interface.

```sh
.venv/bin/python -m unittest discover -s tests -v
```
