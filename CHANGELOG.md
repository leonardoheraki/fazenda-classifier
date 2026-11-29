# Changelog

## 1.2.2 — 2026-11-28

- Renomeia a variável de camada no teste de integração que confere a recuperação após uma gravação parcial de parcela (Flake8 E741).

## 1.2.1 — 2026-11-28

- A gravação de uma nova parcela exige cinco ou mais alturas finitas, positivas e com status válido. O painel informa se o desenho prevê menos de cinco pontos ou se a coleta obteve menos de cinco alturas válidas.
- A tabela de parcelas apresenta os pontos totais e as alturas válidas de cada unidade amostral. Permite selecionar e excluir, após confirmação, uma ou mais parcelas, suas janelas e seus pontos. Isso inclui parcelas incompletas armazenadas nas versões anteriores.

## 1.2.0 — 2026-11-28

- A aba Parcela permite definir largura e comprimento em metros antes de posicionar a parcela no mapa.
- A amostragem utiliza uma janela de 1 × 10 m por 100 m² de parcela. A parcela padrão de 100 × 100 m mantém as 100 posições originais. Uma parcela de 20 × 50 m recebe dez janelas.
- O número de janelas é arredondado ao inteiro mais próximo, com empate para cima e mínimo de uma janela quando a parcela comporta suas dimensões.

## 1.1.2 — 2026-11-22

- O teste da interface utiliza defusedxml para ler o arquivo Qt Designer.

## 1.1.1 — 2026-11-22

Edição pública experimental de inventário florestal, baseada na RC17.

- Mantém parcelas, posicionamento e rotação, alturas MDS–MDT,
  delimitação e medidas de copas, lista de árvores e exportação CSV.
- Inclui exportação de copas em GeoTIFF na resolução nativa.
- Remove a classificação de espécies, a arquitetura CNN,
  o carregamento de modelos e as dependências de aprendizado profundo.
- Não distribui pesos treinados.
- Mantém o perfil CSV de parcelas para integração com Fazenda ECO.
  O relatório de árvores contém medições sem identificação de espécie.

Verificação: 42 testes unitários e 5 testes de integração aprovados
no QGIS 3.40.6/Linux, com dados sintéticos. Esses testes não substituem
a validação científica de campo nem a conferência em outras plataformas.

