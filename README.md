# Diagnóstico de Turnover para PMEs

Ferramenta em Python que transforma a planilha de desligamentos de uma pequena ou média empresa em um **relatório de uma página**: quanto o turnover custou, onde ele se concentra, quais os padrões mais prováveis e uma ação para o próximo mês.

Pensada para empresas **sem time de dados**, que hoje só pagam para repor quem sai e decidem no feeling. A pergunta que o relatório responde não é "qual o índice de turnover", e sim "quanto isso me custou e o que eu faço primeiro".

![Relatório de exemplo](exemplos/relatorio_exemplo.png)

*Relatório gerado a partir de uma rede de restaurantes fictícia ([PDF](exemplos/relatorio_exemplo.pdf)).*

## Privacidade (LGPD) desde a entrada

A ferramenta **recusa** a planilha antes de calcular qualquer coisa se encontrar dado pessoal:

- colunas como nome, CPF, e-mail, telefone, endereço, data de nascimento, salário exato ou dados de saúde;
- CPF, e-mail ou telefone escondidos em qualquer campo de texto;
- nomes no lugar dos códigos de pessoa e de gestor.

Pessoas e gestores entram só como código (P001, G01), datas só com mês e ano, e salário só por faixa. A tabela que liga código a nome fica com a empresa. Dado pseudonimizado ainda é dado pessoal pela LGPD, então o uso real continua exigindo base legal, termo com a empresa e o mínimo de dados.

## O que o relatório mostra

| Seção | Conteúdo |
|---|---|
| 1. Quanto custou | Saídas em 12 meses, taxa de turnover e custo estimado (reposição + vaga vazia + treinamento), com as premissas visíveis |
| 2. Onde se concentra | Saídas e taxa por cargo, gestor e área; saídas por mês e por tempo de casa |
| 3. Padrões mais prováveis | Até 3 hipóteses com os números que as sustentam: equipe de um gestor, saídas nos primeiros 90 dias, cargo crítico, motivo dominante, falta de registro de motivo |
| 4. Ação sugerida | Uma ação para o próximo mês, ligada ao padrão mais forte |

As hipóteses vêm de regras simples e transparentes (estão em `gerar_hipoteses`) e o relatório avisa que elas precisam ser conferidas com a liderança antes de qualquer decisão.

## Como usar

```bash
pip install -r requirements.txt
python diagnostico.py exemplos/restaurante_ficticio.csv --empresa "Rede Sabor (fictícia)"
```

O resultado é um HTML de uma página; no navegador, **Imprimir > Salvar como PDF** gera o arquivo para enviar ao cliente.

Premissas de custo ajustáveis:

```bash
python diagnostico.py planilha.xlsx --custo-reposicao 1800 --dias-vaga-vazia 45 --pct-treinamento 0.7
```

## Formato da planilha

CSV ou Excel, uma linha por pessoa (ativos e desligados). Modelo em [`exemplos/modelo_entrada.csv`](exemplos/modelo_entrada.csv).

| Coluna | Obrigatória | Formato |
|---|---|---|
| `id_pessoa` | sim | código, ex.: P001 |
| `cargo`, `area` | sim | texto |
| `id_gestor` | sim | código, ex.: G01 |
| `admissao` | sim | MM/AAAA |
| `desligamento` | para quem saiu | MM/AAAA |
| `tipo_saida` | para quem saiu | Pedido de demissão / Dispensa sem justa causa / Justa causa / Acordo / Fim de contrato ou experiência |
| `motivo_categoria` | não | Salário e benefícios / Liderança e gestão / Jornada e escala / Oportunidade externa / Mudança ou motivo pessoal / Desempenho / Fim de contrato / Outro / Não informado |
| `motivo_texto` | não | texto curto, sem nomes |
| `faixa_salarial` | não | ex.: 1600-2000 |
| `reposicao_custo` | não | valor pago para repor a vaga |

## Estrutura

```
├── diagnostico.py            # validação LGPD, cálculos, hipóteses e relatório
├── exemplos/
│   ├── gerar_exemplo.py      # gera a rede de restaurantes fictícia
│   ├── restaurante_ficticio.csv
│   ├── modelo_entrada.csv
│   └── relatorio_exemplo.*   # relatório gerado (HTML, PDF e imagem)
└── tests/                    # 14 testes: LGPD, formatos e cálculos
```

## Por que um relatório e não um painel

A primeira ideia era um dashboard de turnover. Mas, trabalhando com recrutamento para PMEs, vejo que quem não tem time de dados não abre painel: age quando alguém diz "você perdeu 3 atendentes em 6 meses, todos com o mesmo gestor, e isso custou R$ X". Por isso o formato é um relatório curto, sempre igual, que dá para gerar de forma automática a cada cliente.

---

Feito por **Eliziane Mota**, Analista de RH | People Analytics · [LinkedIn](https://www.linkedin.com/in/eliziane-mota/)
