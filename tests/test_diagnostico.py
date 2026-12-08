"""Testes da validação LGPD e dos cálculos do diagnóstico. Rode com: pytest"""

import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import diagnostico as d  # noqa: E402


def base(**extra):
    linhas = [
        dict(id_pessoa="P001", cargo="Atendente", area="Salão", id_gestor="G01", admissao="01/2024",
             desligamento="03/2025", tipo_saida="Pedido de demissão", motivo_categoria="Jornada e escala",
             faixa_salarial="1600-2000", reposicao_custo="1000"),
        dict(id_pessoa="P002", cargo="Atendente", area="Salão", id_gestor="G01", admissao="02/2025",
             desligamento="04/2025", tipo_saida="Dispensa sem justa causa", motivo_categoria="Desempenho",
             faixa_salarial="1600-2000", reposicao_custo=""),
        dict(id_pessoa="P003", cargo="Cozinheiro", area="Cozinha", id_gestor="G02", admissao="05/2023",
             desligamento="", tipo_saida="", motivo_categoria="", faixa_salarial="2000-2600", reposicao_custo=""),
        dict(id_pessoa="P004", cargo="Cozinheiro", area="Cozinha", id_gestor="G02", admissao="05/2023",
             desligamento="", tipo_saida="", motivo_categoria="", faixa_salarial="2000-2600", reposicao_custo=""),
    ]
    df = pd.DataFrame(linhas)
    for k, v in extra.items():
        df[k] = v
    return df


# ---------------- LGPD ----------------
def test_recusa_coluna_de_nome():
    with pytest.raises(d.PlanilhaInvalida, match="nome"):
        d.validar(base(Nome="Maria"))


def test_recusa_coluna_com_acento_e_maiuscula():
    with pytest.raises(d.PlanilhaInvalida, match="endereco"):
        d.validar(base(**{"Endereço": "Rua X"}))


def test_recusa_cpf_escondido_no_texto():
    df = base(motivo_texto="")
    df.loc[0, "motivo_texto"] = "saiu, cpf 123.456.789-00"
    with pytest.raises(d.PlanilhaInvalida, match="CPF"):
        d.validar(df)


def test_recusa_email_escondido_no_texto():
    df = base(motivo_texto="")
    df.loc[1, "motivo_texto"] = "contato maria@gmail.com"
    with pytest.raises(d.PlanilhaInvalida, match="e-mail"):
        d.validar(df)


def test_recusa_nome_no_lugar_do_codigo():
    df = base()
    df.loc[0, "id_pessoa"] = "Maria Silva"
    with pytest.raises(d.PlanilhaInvalida, match="códigos"):
        d.validar(df)


def test_aceita_planilha_correta():
    df = d.validar(base())
    assert len(df) == 4


# ---------------- formato ----------------
def test_datas_em_varios_formatos():
    assert d._mes("03/2025") == pd.Timestamp("2025-03-01")
    assert d._mes("2025-03") == pd.Timestamp("2025-03-01")
    with pytest.raises(d.PlanilhaInvalida):
        d._mes("março de 2025")


def test_faixa_salarial():
    assert d._faixa_media("1600-2000") == 1800
    assert d._faixa_media("1.600 a 2.000") == 1800


def test_tipo_de_saida_invalido():
    df = base()
    df.loc[0, "tipo_saida"] = "saiu"
    with pytest.raises(d.PlanilhaInvalida, match="tipo_saida"):
        d.validar(df)


# ---------------- cálculos ----------------
def test_custo_com_premissas():
    df = d.validar(base())
    p = d.Premissas(custo_reposicao_padrao=1500, dias_vaga_vazia=30, pct_treinamento=0.5)
    r = d.calcular(df, "12/2025", p)
    # Duas saídas, salário de referência 1.800:
    # P001: 1.000 (reposição informada) + 1.800 (vaga vazia) + 900 (treinamento) = 3.700
    # P002: 1.500 (padrão)              + 1.800              + 900              = 4.200
    assert len(r.saidas) == 2
    assert r.custo_total == pytest.approx(7900)


def test_saida_com_menos_de_90_dias():
    r = d.calcular(d.validar(base()), "12/2025")
    assert r.pct_menos_90_dias == pytest.approx(0.5)  # P002 ficou 2 meses


def test_fim_de_contrato_nao_entra_no_custo():
    df = base()
    df.loc[0, "tipo_saida"] = "Fim de contrato ou experiência"
    df.loc[0, "motivo_categoria"] = "Fim de contrato"
    r = d.calcular(d.validar(df), "12/2025")
    assert r.saidas.set_index("id_pessoa").loc["P001", "custo_total"] == 0


def test_poucas_saidas_nao_gera_hipotese():
    r = d.calcular(d.validar(base()), "12/2025")
    assert r.hipoteses == []
    assert "Poucas saídas" in r.acao


def test_relatorio_do_exemplo():
    exemplo = Path(__file__).resolve().parents[1] / "exemplos" / "restaurante_ficticio.csv"
    r = d.calcular(d.ler_planilha(exemplo))
    html = d.relatorio_html(r, "Teste")
    assert "Diagnóstico de turnover" in html
    assert r.hipoteses, "o exemplo deveria mostrar ao menos um padrão"
    assert "P0" not in html, "o relatório não pode listar pessoas"
