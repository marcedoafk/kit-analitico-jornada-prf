# Linguagem visual · Kit analítico da Jornada PRF

Direção aprovada: **claro analítico**. Controles nativos do Streamlit, alinhados
com gráficos e exportações. Trata-se de uma adaptação para a web.

| Fundamento | Decisão |
|---|---|
| Cor e superfícies | Branco para leitura, cinza esverdeado para recorte e verde-petróleo para ação. Gráficos usam uma escala sequencial compartilhada entre Plotly e Matplotlib. |
| Tipografia | Fonte do sistema na web, DejaVu Sans nas exportações locais. Títulos compactos e números tabulares nos indicadores. |
| Cantos | 12 px nos componentes, 10 px nos botões. Bordas e contraste de superfície dão estrutura sem camadas de sombra. |
| Espaçamento | Base de 4 px. Conteúdo no mesmo eixo; margens de 32 px no desktop e 16 px em telas estreitas. Tabelas mantêm a densidade nativa. |
| Hierarquia | Cabeçalho compacto, resultados na área principal e controles de recorte na lateral. Volumes do recorte ficam em uma seção recolhível; a volumetria anual fica em destaque no catálogo. |
| Navegação e movimento | As seis abas principais têm foco visível e resposta no pressionamento. A preferência por movimento reduzido remove essa transformação. |

Fontes dos valores: [tema Streamlit](../.streamlit/config.toml),
[espaçamento e estados web](../dados/interface.css) e
[paleta dos gráficos e exportações](../kit/tema.py).
