"""
Diagnóstico de turnover para PMEs: lê a planilha de desligamentos (pseudonimizada)
e gera um relatório de uma página.

Uso:
    python diagnostico.py exemplos/restaurante_ficticio.csv --empresa "Rede Sabor (fictícia)"
    python diagnostico.py planilha.csv --saida relatorio.html --custo-reposicao 1800
"""

from __future__ import annotations

import argparse
import base64
import io
import re
import sys
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from html import escape
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

# Formato da planilha
COLUNAS_OBRIGATORIAS = ["id_pessoa", "cargo", "area", "id_gestor", "admissao", "desligamento", "tipo_saida"]
COLUNAS_OPCIONAIS = ["motivo_categoria", "motivo_texto", "faixa_salarial", "reposicao_custo"]

TIPOS_SAIDA = {
    "pedido de demissão": "voluntaria",
    "dispensa sem justa causa": "involuntaria",
    "justa causa": "involuntaria",
    "acordo": "involuntaria",
    "fim de contrato ou experiência": "fim_contrato",
}

MOTIVOS = [
    "Salário e benefícios", "Liderança e gestão", "Jornada e escala", "Oportunidade externa",
    "Mudança ou motivo pessoal", "Desempenho", "Fim de contrato", "Outro", "Não informado",
]

# Colunas que nunca podem entrar (comparadas sem acento, minúsculas)
COLUNAS_PROIBIDAS = {
    "nome", "nome_completo", "cpf", "rg", "pis", "ctps", "email", "e_mail", "telefone", "celular",
    "whatsapp", "data_nascimento", "nascimento", "idade", "endereco", "cep", "bairro",
    "salario", "salario_exato", "cid", "laudo", "saude", "doenca", "religiao", "raca", "etnia",
}

PADROES_PESSOAIS = {
    "CPF": re.compile(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b"),
    "e-mail": re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"),
    "telefone": re.compile(r"\(?\b\d{2}\)?\s?9?\d{4}-?\d{4}\b"),
}


class PlanilhaInvalida(Exception):
    """A planilha não segue o formato ou contém dado pessoal proibido."""


def _normalizar(texto: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", str(texto)).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", sem_acento.lower()).strip("_")


def _mes(valor) -> pd.Timestamp | None:
    """Aceita mês/ano em 'MM/AAAA', 'AAAA-MM' ou 'AAAA-MM-DD' e devolve o 1º dia do mês."""
    if pd.isna(valor) or str(valor).strip() == "":
        return None
    s = str(valor).strip()
    for padrao in (r"^(\d{1,2})/(\d{4})$", r"^(\d{4})-(\d{1,2})(?:-\d{1,2})?$"):
        m = re.match(padrao, s)
        if m:
            a, b = m.groups()
            mes, ano = (int(a), int(b)) if "/" in s else (int(b), int(a))
            if 1 <= mes <= 12:
                return pd.Timestamp(year=ano, month=mes, day=1)
    raise PlanilhaInvalida(f"Data '{s}' fora do formato mês/ano (use MM/AAAA).")


def _faixa_media(valor) -> float | None:
    """'1800-2200' ou '1.800 a 2.200' -> 2000.0"""
    if pd.isna(valor) or str(valor).strip() == "":
        return None
    numeros = [float(n.replace(".", "").replace(",", ".")) for n in re.findall(r"\d[\d.,]*", str(valor))]
    return sum(numeros[:2]) / len(numeros[:2]) if numeros else None


# Leitura e validação
def ler_planilha(caminho: str | Path) -> pd.DataFrame:
    caminho = Path(caminho)
    if caminho.suffix.lower() in (".xlsx", ".xls"):
        bruto = pd.read_excel(caminho, dtype=str)
    else:
        bruto = pd.read_csv(caminho, dtype=str, sep=None, engine="python", encoding="utf-8-sig")
    return validar(bruto)


def validar(bruto: pd.DataFrame) -> pd.DataFrame:
    df = bruto.copy()
    df.columns = [_normalizar(c) for c in df.columns]

    proibidas = sorted(set(df.columns) & COLUNAS_PROIBIDAS)
    if proibidas:
        raise PlanilhaInvalida(
            "A planilha tem colunas com dado pessoal que não pode entrar no diagnóstico: "
            + ", ".join(proibidas) + ". Remova essas colunas e envie de novo."
        )
    faltando = [c for c in COLUNAS_OBRIGATORIAS if c not in df.columns]
    if faltando:
        raise PlanilhaInvalida("Faltam colunas obrigatórias: " + ", ".join(faltando) + ".")
    for c in COLUNAS_OPCIONAIS:
        if c not in df.columns:
            df[c] = None

    # Procura CPF, e-mail ou telefone escondidos em qualquer coluna de texto
    for coluna in df.columns:
        for tipo, padrao in PADROES_PESSOAIS.items():
            linhas = df.index[df[coluna].fillna("").astype(str).str.contains(padrao)].tolist()
            if linhas:
                numeros = ", ".join(str(i + 2) for i in linhas[:5])
                raise PlanilhaInvalida(
                    f"Parece haver {tipo} na coluna '{coluna}' (linhas {numeros} da planilha). "
                    "Apague o dado pessoal e envie de novo."
                )

    # Os identificadores precisam ser códigos, não nomes
    for coluna in ("id_pessoa", "id_gestor"):
        ruins = df[~df[coluna].fillna("").str.fullmatch(r"[A-Za-z]{0,3}\d{1,6}")]
        if len(ruins):
            raise PlanilhaInvalida(
                f"A coluna '{coluna}' deve ter só códigos (ex.: P001, G01). "
                f"Valores fora do padrão em {len(ruins)} linha(s)."
            )
    if df.id_pessoa.duplicated().any():
        raise PlanilhaInvalida("Há id_pessoa repetido. Cada pessoa deve aparecer uma vez.")

    df["admissao"] = df["admissao"].map(_mes)
    df["desligamento"] = df["desligamento"].map(_mes)
    if df.admissao.isna().any():
        raise PlanilhaInvalida("Toda pessoa precisa de mês de admissão.")
    if (df.desligamento < df.admissao).any():
        raise PlanilhaInvalida("Há desligamento anterior à admissão.")

    tipo = df["tipo_saida"].fillna("").str.strip().str.lower()
    desligados = df.desligamento.notna()
    invalidos = desligados & ~tipo.isin(TIPOS_SAIDA)
    if invalidos.any():
        raise PlanilhaInvalida(
            "tipo_saida inválido em pessoas desligadas. Use: " + "; ".join(TIPOS_SAIDA) + "."
        )
    df["natureza_saida"] = tipo.map(TIPOS_SAIDA).where(desligados)

    df["motivo_categoria"] = df["motivo_categoria"].fillna("Não informado").where(desligados)
    fora = desligados & ~df.motivo_categoria.isin(MOTIVOS)
    if fora.any():
        raise PlanilhaInvalida("motivo_categoria fora da lista. Use: " + "; ".join(MOTIVOS) + ".")

    df["salario_ref"] = df["faixa_salarial"].map(_faixa_media)
    df["reposicao_custo"] = pd.to_numeric(
        df["reposicao_custo"].astype(str).str.replace(".", "", regex=False).str.replace(",", ".", regex=False),
        errors="coerce",
    )
    return df


# Cálculos
@dataclass
class Premissas:
    custo_reposicao_padrao: float = 1500.0  # taxa de recrutamento quando a planilha não informa
    dias_vaga_vazia: int = 30               # tempo médio até a nova pessoa começar
    pct_treinamento: float = 0.5            # custo de treinar e da produtividade menor, em salários
    salario_padrao: float = 2000.0          # quando a faixa salarial não é informada


@dataclass
class Diagnostico:
    referencia: pd.Timestamp
    inicio: pd.Timestamp
    headcount_atual: int
    headcount_medio: float
    saidas: pd.DataFrame
    taxa_turnover: float
    pct_voluntaria: float
    pct_menos_90_dias: float
    custo_total: float
    custo_por_saida: float
    por_cargo: pd.DataFrame
    por_area: pd.DataFrame
    por_gestor: pd.DataFrame
    por_tempo_casa: pd.DataFrame
    por_motivo: pd.Series
    por_mes: pd.Series
    hipoteses: list = field(default_factory=list)
    acao: str = ""
    premissas: Premissas = field(default_factory=Premissas)


FAIXAS_CASA = [(0, 3, "Até 3 meses"), (3, 6, "3 a 6 meses"), (6, 12, "6 a 12 meses"),
               (12, 24, "1 a 2 anos"), (24, 10_000, "Mais de 2 anos")]


def _meses_entre(a: pd.Timestamp, b: pd.Timestamp) -> int:
    return (b.year - a.year) * 12 + (b.month - a.month)


def _ativos_em(df, mes):
    return df[(df.admissao <= mes) & (df.desligamento.isna() | (df.desligamento > mes))]


def _taxa_por(df, saidas, coluna, inicio, fim):
    hc = (_ativos_em(df, inicio - pd.DateOffset(months=1))[coluna].value_counts() + _ativos_em(df, fim)[coluna].value_counts()) / 2
    hc = hc.reindex(df[coluna].unique()).fillna(0)
    t = pd.DataFrame({"saidas": saidas[coluna].value_counts(), "headcount_medio": hc}).fillna(0)
    t["taxa"] = t.saidas / t.headcount_medio.where(t.headcount_medio > 0)
    t["pct_das_saidas"] = t.saidas / max(len(saidas), 1)
    return t.sort_values("saidas", ascending=False)


def calcular(df: pd.DataFrame, referencia: str | None = None, premissas: Premissas | None = None) -> Diagnostico:
    p = premissas or Premissas()
    ref = _mes(referencia) if referencia else (df.desligamento.max() if df.desligamento.notna().any() else df.admissao.max())
    inicio = ref - pd.DateOffset(months=11)

    saidas = df[(df.desligamento >= inicio) & (df.desligamento <= ref)].copy()
    hc_inicio = len(_ativos_em(df, inicio - pd.DateOffset(months=1)))
    hc_fim = len(_ativos_em(df, ref))
    hc_medio = (hc_inicio + hc_fim) / 2

    saidas["meses_casa"] = [_meses_entre(a, d) for a, d in zip(saidas.admissao, saidas.desligamento)]
    saidas["tempo_casa"] = pd.cut(saidas.meses_casa, [f[0] for f in FAIXAS_CASA] + [FAIXAS_CASA[-1][1]],
                                  right=False, labels=[f[2] for f in FAIXAS_CASA])

    salario = saidas.salario_ref.fillna(p.salario_padrao)
    saidas["custo_reposicao"] = saidas.reposicao_custo.fillna(p.custo_reposicao_padrao)
    saidas["custo_vaga_vazia"] = salario * p.dias_vaga_vazia / 30
    saidas["custo_treinamento"] = salario * p.pct_treinamento
    # Fim de contrato planejado (temporário) não gera reposição forçada
    planejado = saidas.natureza_saida == "fim_contrato"
    for col in ("custo_reposicao", "custo_vaga_vazia", "custo_treinamento"):
        saidas.loc[planejado, col] = 0
    saidas["custo_total"] = saidas[["custo_reposicao", "custo_vaga_vazia", "custo_treinamento"]].sum(axis=1)

    n = len(saidas)
    d = Diagnostico(
        referencia=ref, inicio=inicio, headcount_atual=hc_fim, headcount_medio=hc_medio, saidas=saidas,
        taxa_turnover=n / hc_medio if hc_medio else 0.0,
        pct_voluntaria=(saidas.natureza_saida == "voluntaria").mean() if n else 0.0,
        pct_menos_90_dias=(saidas.meses_casa < 3).mean() if n else 0.0,
        custo_total=saidas.custo_total.sum(),
        custo_por_saida=saidas.custo_total.sum() / n if n else 0.0,
        por_cargo=_taxa_por(df, saidas, "cargo", inicio, ref),
        por_area=_taxa_por(df, saidas, "area", inicio, ref),
        por_gestor=_taxa_por(df, saidas, "id_gestor", inicio, ref),
        por_tempo_casa=saidas.tempo_casa.value_counts().reindex([f[2] for f in FAIXAS_CASA]).fillna(0).astype(int).to_frame("saidas"),
        por_motivo=saidas[saidas.natureza_saida == "voluntaria"].motivo_categoria.value_counts(),
        por_mes=saidas.groupby(saidas.desligamento.dt.to_period("M")).size()
               .reindex(pd.period_range(inicio, ref, freq="M"), fill_value=0),
        premissas=p,
    )
    d.hipoteses, d.acao = gerar_hipoteses(d)
    return d


# Hipóteses e ação sugerida
def _pct(x: float) -> str:
    return f"{x:.0%}".replace(".", ",")


def gerar_hipoteses(d: Diagnostico) -> tuple[list[dict], str]:
    candidatas = []
    n = len(d.saidas)
    if n < 3:
        return [], "Poucas saídas no período para identificar padrões. Mantenha o registro mensal e refaça o diagnóstico em 6 meses."

    g = d.por_gestor.iloc[0]
    if g.pct_das_saidas >= 0.30 and g.taxa >= 1.5 * d.taxa_turnover:
        candidatas.append(dict(
            forca=g.pct_das_saidas * (g.taxa / d.taxa_turnover),
            titulo=f"As saídas se concentram na equipe do gestor {g.name}",
            evidencia=f"{int(g.saidas)} de {n} saídas ({_pct(g.pct_das_saidas)}); taxa de turnover da equipe de "
                      f"{_pct(g.taxa)}, contra {_pct(d.taxa_turnover)} na empresa.",
            acao=f"Conversar com o gestor {g.name} e com quem ainda está na equipe (entrevista de permanência) "
                 "para entender o que está levando as pessoas a sair.",
        ))

    if d.pct_menos_90_dias >= 0.30:
        cedo = d.saidas[d.saidas.meses_casa < 3]
        cargo = cedo.cargo.value_counts()
        candidatas.append(dict(
            forca=d.pct_menos_90_dias * 2,
            titulo="Muita gente sai nos primeiros 90 dias",
            evidencia=f"{len(cedo)} de {n} saídas ({_pct(d.pct_menos_90_dias)}) com menos de 3 meses de casa; "
                      f"cargo mais afetado: {cargo.index[0]} ({cargo.iloc[0]} saídas).",
            acao="Rever como a vaga é apresentada na seleção e criar um acompanhamento de integração "
                 "com conversas no 15º, 45º e 80º dia.",
        ))

    c = d.por_cargo[d.por_cargo.headcount_medio >= 3].sort_values("taxa", ascending=False)
    if len(c) and c.iloc[0].taxa >= 1.5 * d.taxa_turnover:
        cg = c.iloc[0]
        candidatas.append(dict(
            forca=cg.pct_das_saidas * (cg.taxa / d.taxa_turnover),
            titulo=f"O cargo de {cg.name} tem rotatividade bem acima da média",
            evidencia=f"Taxa de {_pct(cg.taxa)} no cargo, contra {_pct(d.taxa_turnover)} na empresa "
                      f"({int(cg.saidas)} saídas).",
            acao=f"Comparar salário, escala e condições do cargo de {cg.name} com o mercado local.",
        ))

    if len(d.por_motivo) and d.por_motivo.sum() >= 3:
        m, qtd = d.por_motivo.index[0], d.por_motivo.iloc[0]
        share = qtd / d.por_motivo.sum()
        if share >= 0.35 and m not in ("Não informado", "Outro"):
            acoes = {
                "Salário e benefícios": "Comparar a faixa salarial dos cargos com mais saídas com a média do mercado local.",
                "Liderança e gestão": "Levantar quais gestores concentram esse motivo e oferecer acompanhamento a eles.",
                "Jornada e escala": "Rever escalas e folgas dos cargos operacionais com quem trabalha nelas.",
                "Oportunidade externa": "Mapear para onde as pessoas estão indo e o que essas empresas oferecem.",
            }
            candidatas.append(dict(
                forca=share * 1.5,
                titulo=f"O motivo mais citado nas saídas voluntárias é \"{m}\"",
                evidencia=f"{qtd} de {int(d.por_motivo.sum())} pedidos de demissão ({_pct(share)}).",
                acao=acoes.get(m, "Aprofundar esse motivo em entrevistas de desligamento estruturadas."),
            ))

    if d.por_motivo.get("Não informado", 0) / max(d.por_motivo.sum(), 1) >= 0.5:
        candidatas.append(dict(
            forca=0.3,
            titulo="Falta informação sobre o motivo das saídas",
            evidencia=f"{d.por_motivo.get('Não informado', 0)} de {int(d.por_motivo.sum())} pedidos de demissão "
                      "sem motivo registrado.",
            acao="Implantar uma entrevista de desligamento curta, com as categorias de motivo deste diagnóstico.",
        ))

    candidatas.sort(key=lambda h: h["forca"], reverse=True)
    escolhidas = candidatas[:3]
    acao = escolhidas[0]["acao"] if escolhidas else (
        "Nenhum padrão forte apareceu. Mantenha o registro dos motivos de saída e refaça o diagnóstico em 6 meses.")
    return escolhidas, acao


# Relatório (HTML para imprimir em PDF)
AZUL, CINZA, TEXTO, TEXTO2 = "#257de0", "#c4c4c4", "#191919", "#666666"


def _brl(v: float) -> str:
    return "R$ " + f"{v:,.0f}".replace(",", ".")


def _svg(fig) -> str:
    buf = io.BytesIO()
    fig.savefig(buf, format="svg", bbox_inches="tight")
    plt.close(fig)
    return buf.getvalue().decode()


def _estilo(ax):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.spines["left"].set_color("#d9d9d9")
    ax.spines["bottom"].set_color("#d9d9d9")
    ax.tick_params(colors=TEXTO2, labelsize=8)
    ax.grid(axis="y", color="#ececec", lw=0.8)
    ax.set_axisbelow(True)


def grafico_mes(d: Diagnostico) -> str:
    fig, ax = plt.subplots(figsize=(4.2, 1.9))
    rotulos = [p.strftime("%m/%y") for p in d.por_mes.index]
    ax.bar(rotulos, d.por_mes.values, color=AZUL, width=0.6)
    _estilo(ax)
    ax.tick_params(axis="x", rotation=90)
    ax.yaxis.get_major_locator().set_params(integer=True)
    return _svg(fig)


def grafico_tempo_casa(d: Diagnostico) -> str:
    fig, ax = plt.subplots(figsize=(4.2, 1.9))
    t = d.por_tempo_casa.saidas
    cores = [AZUL if i == 0 else CINZA for i in range(len(t))]
    ax.barh(t.index[::-1], t.values[::-1], color=cores[::-1], height=0.6)
    _estilo(ax)
    ax.grid(axis="y", visible=False)
    ax.grid(axis="x", color="#ececec", lw=0.8)
    ax.xaxis.get_major_locator().set_params(integer=True)
    return _svg(fig)


def _tabela(t: pd.DataFrame, rotulo: str, limite: int = 4) -> str:
    linhas = "".join(
        f"<tr><td>{escape(str(i))}</td><td class='n'>{int(r.saidas)}</td>"
        f"<td class='n'>{_pct(r.taxa) if pd.notna(r.taxa) else '-'}</td></tr>"
        for i, r in t.head(limite).iterrows()
    )
    return (f"<table><thead><tr><th>{rotulo}</th><th class='n'>Saídas</th><th class='n'>Taxa</th></tr></thead>"
            f"<tbody>{linhas}</tbody></table>")


def relatorio_html(d: Diagnostico, empresa: str) -> str:
    p = d.premissas
    periodo = f"{d.inicio.strftime('%m/%Y')} a {d.referencia.strftime('%m/%Y')}"
    hip = "".join(
        f"<li><strong>{escape(h['titulo'])}.</strong> <span>{escape(h['evidencia'])}</span></li>" for h in d.hipoteses
    ) or "<li>Nenhum padrão forte identificado no período.</li>"
    return f"""<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8">
<title>Diagnóstico de turnover | {escape(empresa)}</title>
<style>
  @page {{ size: A4; margin: 12mm; }}
  * {{ box-sizing: border-box; }}
  body {{ font-family: "Segoe UI", Inter, Arial, sans-serif; color: {TEXTO}; margin: 0 auto; max-width: 190mm;
         font-size: 10.5pt; line-height: 1.35; padding: 8mm 0; }}
  h1 {{ font-size: 17pt; margin: 0; }}
  h2 {{ font-size: 11.5pt; margin: 0 0 6px; padding-bottom: 3px; border-bottom: 2px solid {AZUL}; }}
  .sub {{ color: {TEXTO2}; font-size: 9pt; margin: 2px 0 12px; }}
  .kpis {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; margin-bottom: 12px; }}
  .kpi {{ border: 1px solid #e3e3e3; border-radius: 6px; padding: 8px 10px; }}
  .kpi b {{ display: block; font-size: 16pt; }}
  .kpi span {{ color: {TEXTO2}; font-size: 8.5pt; }}
  .grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 12px; margin-bottom: 10px; }}
  section {{ margin-bottom: 10px; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 9pt; }}
  th {{ text-align: left; color: {TEXTO2}; font-weight: 600; border-bottom: 1px solid #ddd; padding: 2px 4px; }}
  td {{ border-bottom: 1px solid #f0f0f0; padding: 2px 4px; }}
  .n {{ text-align: right; }}
  .graf svg {{ width: 100%; height: auto; }}
  .graf p {{ margin: 0; color: {TEXTO2}; font-size: 8.5pt; }}
  ol {{ margin: 0; padding-left: 18px; }} ol li {{ margin-bottom: 4px; }} ol span {{ color: #333; }}
  .acao {{ background: #eef5fd; border-left: 4px solid {AZUL}; padding: 8px 10px; border-radius: 4px; }}
  .aviso {{ font-size: 8.5pt; color: {TEXTO2}; }}
  footer {{ font-size: 8pt; color: {TEXTO2}; border-top: 1px solid #e3e3e3; padding-top: 6px; margin-top: 8px; }}
</style></head><body>
<h1>Diagnóstico de turnover</h1>
<p class="sub">{escape(empresa)} · últimos 12 meses ({periodo}) · gerado em {date.today().strftime('%d/%m/%Y')}</p>

<div class="kpis">
  <div class="kpi"><b>{len(d.saidas)}</b><span>saídas em 12 meses</span></div>
  <div class="kpi"><b>{_pct(d.taxa_turnover)}</b><span>turnover anual (headcount médio {d.headcount_medio:.0f})</span></div>
  <div class="kpi"><b>{_brl(d.custo_total)}</b><span>custo estimado ({_brl(d.custo_por_saida)} por saída)</span></div>
  <div class="kpi"><b>{_pct(d.pct_menos_90_dias)}</b><span>saíram com menos de 3 meses</span></div>
</div>

<section><h2>1. Quanto custou</h2>
<p>Em 12 meses, a empresa perdeu {len(d.saidas)} pessoas, {_pct(d.pct_voluntaria)} delas por pedido de demissão.
Somando reposição, dias com a vaga vazia e treinamento de quem entra, o custo estimado é de
<strong>{_brl(d.custo_total)}</strong>.</p></section>

<div class="grid">
  <div class="graf"><p>Saídas por mês</p>{grafico_mes(d)}</div>
  <div class="graf"><p>Saídas por tempo de casa</p>{grafico_tempo_casa(d)}</div>
</div>

<section><h2>2. Onde se concentra</h2>
<div class="grid" style="grid-template-columns: 1fr 1fr 1fr; gap: 10px;">
  {_tabela(d.por_cargo, "Cargo")}
  {_tabela(d.por_gestor, "Gestor")}
  {_tabela(d.por_area, "Área")}
</div></section>

<section><h2>3. Padrões mais prováveis</h2>
<ol>{hip}</ol>
<p class="aviso">Hipóteses levantadas a partir dos números. Precisam ser conferidas com a liderança antes de qualquer decisão.</p>
</section>

<section><h2>4. Ação sugerida para o próximo mês</h2>
<div class="acao">{escape(d.acao)}</div></section>

<footer>
Premissas do custo: reposição pela taxa informada na planilha (ou {_brl(p.custo_reposicao_padrao)} quando ausente);
vaga vazia por {p.dias_vaga_vazia} dias; treinamento e adaptação equivalentes a {_pct(p.pct_treinamento)} de um salário;
salário pelo ponto médio da faixa (ou {_brl(p.salario_padrao)} quando ausente). Fim de contrato planejado não entra no custo.
Taxa = saídas ÷ headcount médio do período. Dados pseudonimizados: nenhuma pessoa é identificada neste relatório.
</footer>
</body></html>"""


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Gera o diagnóstico de turnover de uma página.")
    ap.add_argument("planilha", help="CSV ou Excel no formato de exemplos/modelo_entrada.csv")
    ap.add_argument("--empresa", default="Empresa", help="Nome que aparece no relatório")
    ap.add_argument("--saida", default="relatorio_turnover.html", help="Arquivo HTML de saída")
    ap.add_argument("--referencia", help="Último mês do período, MM/AAAA (padrão: último desligamento)")
    ap.add_argument("--custo-reposicao", type=float, default=Premissas.custo_reposicao_padrao)
    ap.add_argument("--dias-vaga-vazia", type=int, default=Premissas.dias_vaga_vazia)
    ap.add_argument("--pct-treinamento", type=float, default=Premissas.pct_treinamento)
    args = ap.parse_args(argv)

    try:
        df = ler_planilha(args.planilha)
    except PlanilhaInvalida as e:
        print(f"Planilha recusada: {e}", file=sys.stderr)
        return 2

    premissas = Premissas(args.custo_reposicao, args.dias_vaga_vazia, args.pct_treinamento)
    d = calcular(df, args.referencia, premissas)
    Path(args.saida).write_text(relatorio_html(d, args.empresa), encoding="utf-8")
    print(f"Relatório gerado: {args.saida}")
    print(f"  {len(d.saidas)} saídas | turnover {_pct(d.taxa_turnover)} | custo {_brl(d.custo_total)}")
    for h in d.hipoteses:
        print(f"  - {h['titulo']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
