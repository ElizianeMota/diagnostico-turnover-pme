"""
Gera a planilha de exemplo: Rede Sabor, uma rede FICTÍCIA de restaurantes com 3 unidades em Recife.

A planilha já vem no formato pseudonimizado que o diagnóstico exige:
códigos no lugar de nomes, datas só com mês/ano e salário só por faixa.

Uso:
    python exemplos/gerar_exemplo.py
"""

from pathlib import Path

import numpy as np
import pandas as pd

rng = np.random.default_rng(7)
PASTA = Path(__file__).resolve().parent

# cargo, área, faixa salarial, quantidade de vagas, gestores possíveis
ESTRUTURA = [
    ("Atendente de salão", "Salão", "1600-1900", 24, ["G01", "G02", "G03"]),
    ("Cozinheiro(a)", "Cozinha", "2000-2600", 12, ["G04", "G05"]),
    ("Auxiliar de cozinha", "Cozinha", "1550-1800", 16, ["G04", "G05"]),
    ("Caixa", "Salão", "1700-2000", 6, ["G01", "G02", "G03"]),
    ("Entregador(a)", "Delivery", "1600-2100", 8, ["G06"]),
    ("Líder de turno", "Salão", "2600-3200", 6, ["G01", "G02", "G03"]),
    ("Auxiliar administrativo", "Administrativo", "2000-2500", 4, ["G07"]),
]

# Probabilidade mensal de saída por gestor: G03 com equipe instável
SAIDA_GESTOR = {"G01": 0.022, "G02": 0.025, "G03": 0.05, "G04": 0.030, "G05": 0.028, "G06": 0.035, "G07": 0.010}
INICIO, FIM = pd.Period("2024-01", "M"), pd.Period("2025-12", "M")

linhas = []
prox = 1


def admitir(mes, cargo, gestor=None):
    global prox
    nome, area, faixa, _, gestores = cargo
    linhas.append(dict(
        id_pessoa=f"P{prox:03d}", cargo=nome, area=area, id_gestor=gestor or str(rng.choice(gestores, p=[0.3, 0.3, 0.4] if len(gestores) == 3 else None)),
        admissao=mes, desligamento=None, tipo_saida="", motivo_categoria="", motivo_texto="",
        faixa_salarial=faixa, reposicao_custo="",
    ))
    prox += 1


# Quadro em dez/2023
for cargo in ESTRUTURA:
    for _ in range(cargo[3]):
        admitir(pd.Period("2023-12", "M") - int(rng.integers(0, 48)), cargo)

for mes in pd.period_range(INICIO, FIM, freq="M"):
    for l in [l for l in linhas if l["desligamento"] is None and l["admissao"] < mes]:
        meses_casa = (mes - l["admissao"]).n
        risco = SAIDA_GESTOR[l["id_gestor"]] * (3.0 if meses_casa < 3 else 1.0)
        if rng.random() < risco:
            l["desligamento"] = mes
            voluntaria = rng.random() < 0.65
            if voluntaria:
                l["tipo_saida"] = "Pedido de demissão"
                pesos = ([0.10, 0.60, 0.15, 0.10, 0.05] if l["id_gestor"] == "G03"
                         else [0.30, 0.10, 0.25, 0.20, 0.15])
                l["motivo_categoria"] = rng.choice(
                    ["Salário e benefícios", "Liderança e gestão", "Jornada e escala",
                     "Oportunidade externa", "Mudança ou motivo pessoal"], p=pesos)
            else:
                l["tipo_saida"] = rng.choice(["Dispensa sem justa causa", "Acordo"], p=[0.8, 0.2])
                l["motivo_categoria"] = rng.choice(["Desempenho", "Não informado"], p=[0.6, 0.4])
            l["reposicao_custo"] = "1500" if rng.random() < 0.7 else ""
            # reposição: mesma vaga, mesma equipe, reaberta no mês seguinte
            cargo = next(c for c in ESTRUTURA if c[0] == l["cargo"])
            admitir(mes + 1, cargo, l["id_gestor"]) if mes < FIM else None

df = pd.DataFrame(linhas)
for col in ("admissao", "desligamento"):
    df[col] = df[col].map(lambda p: p.strftime("%m/%Y") if pd.notna(p) else "")

df.to_csv(PASTA / "restaurante_ficticio.csv", index=False, encoding="utf-8")
print(f"{len(df)} pessoas | {df.desligamento.ne('').sum()} desligamentos -> exemplos/restaurante_ficticio.csv")
