"""Reforma Tributária: cronograma de transição (dado versionado no repositório) e a calculadora atual × pós-Reforma.

Os números saem daqui, nunca do modelo: o Claude só comenta o que a calculadora entregou. O modelo é simplificado e
declara as premissas e os limites em cada resposta.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from ..contratos import ParametrosCenario

ARQUIVO = Path(__file__).resolve().parent / "regras" / "cronograma_reforma.json"
ULTIMO_ANO = 2033
# A comparação é sempre com o sistema de 2026, e o resultado diz isso: em 2027 PIS/Cofins já não são a regra vigente
BASE_ANO = 2026
BASE_NOME = f"regime de {BASE_ANO}"

# Padrões quando o pedido não traz a alíquota (vão nas premissas, marcados como padrão)
PIS_COFINS = {"lucro_presumido": 0.0365, "lucro_real": 0.0925}   # cumulativo 0,65% + 3%; não cumulativo 1,65% + 7,6%
ICMS_PADRAO, ISS_PADRAO, IPI_PADRAO = 0.19, 0.05, 0.0

LIMITACOES = [
    ("Base de cálculo única (o faturamento) para todos os tributos: ignora ICMS por dentro e a exclusão do ICMS da "
     "base do PIS/Cofins."),
    "Crédito simplificado: a fração informada de compras gera crédito à mesma alíquota.",
    ("Não cobre o Simples Nacional, regimes diferenciados (reduções de 30% e 60%, cesta básica), Imposto Seletivo, "
     "substituição tributária, ZFM nem o efeito de caixa do split payment."),
]


@lru_cache
def cronograma() -> dict:
    return json.loads(ARQUIVO.read_text(encoding="utf-8"))


def fase(ano: int) -> dict:
    """Regras do ano; depois de 2033 vale o regime pleno."""
    anos = cronograma()["anos"]
    return {"ano": ano, **anos[str(min(max(ano, 2026), ULTIMO_ANO))]}


def resumo_cronograma() -> str:
    """Texto curto do cronograma para o prompt do agente."""
    c = cronograma()
    linhas = [f"{ano}: {regra['observacao']}" for ano, regra in c["anos"].items()]
    return f"Cronograma da Reforma (versão {c['versao']}; fontes: {'; '.join(c['fontes'])})\n" + "\n".join(linhas)


def _r(v: float) -> float:
    return round(v, 2)


def _pct(v: float, casas: int = 2) -> str:
    return f"{v * 100:.{casas}f}%".replace(".", ",")


def _brl(v: float) -> str:
    return "R$ " + f"{v:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")


def calcular(p: ParametrosCenario) -> dict:
    """Tributos sobre o consumo no regime de 2026 × no ano pedido, com as premissas usadas."""
    c = cronograma()
    f = fase(p.ano)
    if p.regime == "simples":
        return {"suportado": False, "ano": p.ano, "fase": f,
                "motivo": "A calculadora não cobre o Simples Nacional (DAS, opção pelo regime regular de IBS/CBS). "
                          "Use a análise qualitativa ou a skill do Simples híbrido.",
                "limitacoes": LIMITACOES}

    fat, compras = p.faturamento_anual, p.faturamento_anual * p.compras_creditaveis_pct
    premissas = [f"Faturamento anual de {_brl(fat)}; compras que geram crédito: {_pct(p.compras_creditaveis_pct, 0)}.",
                 (f"Base de comparação: {BASE_NOME} (PIS/Cofins, ICMS, ISS e IPI integrais), não o regime da data "
                 "do pedido.")]

    def aliquota(valor: float | None, padrao: float, nome: str) -> float:
        if valor is None:
            premissas.append(f"{nome}: {_pct(padrao)} (padrão do JARVIS; informe a alíquota real).")
            return padrao
        premissas.append(f"{nome}: {_pct(valor)} (informada).")
        return valor

    pis_cofins = PIS_COFINS[p.regime]
    premissas.append(f"PIS/Cofins: {_pct(pis_cofins)} "
                     f"({'cumulativo' if p.regime == 'lucro_presumido' else 'não cumulativo'}).")
    icms = aliquota(p.aliquota_icms, ICMS_PADRAO, "ICMS") if p.atividade != "servicos" else 0.0
    iss = aliquota(p.aliquota_iss, ISS_PADRAO, "ISS") if p.atividade == "servicos" else 0.0
    ipi = aliquota(p.aliquota_ipi, IPI_PADRAO, "IPI") if p.atividade == "industria" else 0.0
    ref, part_cbs = p.aliquota_referencia, c["participacao_cbs_estimada"]
    cbs_do_ano = f.get("cbs_fixada")
    if cbs_do_ano is not None:   # fixada em lei: vale mais que a referência informada, que é do regime pleno
        premissas.append(f"CBS: {_pct(cbs_do_ano)} (FIXADA: {f['cbs_fonte']}); IBS: {_pct(f['ibs_fixo'])}.")
        if ref is not None:
            premissas.append(f"A referência informada ({_pct(ref)}) não foi usada: a CBS de {p.ano} já está fixada.")
    elif f["fase"] == "cbs" and ref is None:
        cbs_do_ano = c["anos"]["2027"]["cbs_fixada"]
        premissas.append(f"CBS: {_pct(cbs_do_ano)} (ESTIMATIVA: repete a de 2027; a de {p.ano} ainda não foi fixada); "
                         f"IBS: {_pct(f['ibs_fixo'])}.")
    else:
        if ref is None:
            ref = c["aliquota_referencia_estimada"]
            premissas.append(f"IBS + CBS: {_pct(ref)} (ESTIMATIVA; a alíquota de referência ainda não foi fixada).")
        else:
            premissas.append(f"IBS + CBS: {_pct(ref)} (informada).")
        premissas.append(f"Divisão estimada: CBS {_pct(part_cbs, 0)} e IBS {_pct(1 - part_cbs, 0)} da referência.")

    credito_pc = compras if p.regime == "lucro_real" else 0.0   # presumido: PIS/Cofins cumulativo, sem crédito

    def tributos(fator_pc: float, fator_ipi: float, fator_icms_iss: float, cbs: float, ibs: float) -> dict:
        t = {
            "pis_cofins": (fat - credito_pc) * pis_cofins * fator_pc,
            "icms": (fat - compras) * icms * fator_icms_iss,
            "iss": fat * iss * fator_icms_iss,
            "ipi": (fat - compras) * ipi * fator_ipi,
            "cbs": (fat - compras) * cbs,
            "ibs": (fat - compras) * ibs,
        }
        t = {k: _r(max(v, 0.0)) for k, v in t.items()}
        t["total"] = _r(sum(t.values()))
        t["carga_pct"] = round(100 * t["total"] / fat, 2)
        return t

    base = tributos(1.0, 1.0, 1.0, 0.0, 0.0)
    if f["fase"] == "teste":
        cbs = ibs = 0.0   # 0,9% + 0,1% compensáveis com PIS/Cofins: sem efeito líquido
    elif f["fase"] == "cbs":
        cbs, ibs = (cbs_do_ano if cbs_do_ano is not None else ref * part_cbs - f["ibs_fixo"]), f["ibs_fixo"]
    else:
        cbs, ibs = ref * part_cbs, ref * (1 - part_cbs) * (1 - f["icms_iss"])
    pos = tributos(f["pis_cofins"], f["ipi"], f["icms_iss"], cbs, ibs)
    return {
        "suportado": True,
        "ano": p.ano,
        "fase": f,
        "aliquotas_no_ano": {"cbs": round(cbs, 4), "ibs": round(ibs, 4), "icms_iss_fator": f["icms_iss"]},
        "base": BASE_NOME,
        "regime_2026": base,
        "pos_reforma": pos,
        "diferenca": {"valor": _r(pos["total"] - base["total"]),
                      "pct": round(100 * (pos["total"] - base["total"]) / base["total"], 2) if base["total"] else None},
        "premissas": premissas,
        "limitacoes": LIMITACOES,
        "cronograma_versao": c["versao"],
    }
