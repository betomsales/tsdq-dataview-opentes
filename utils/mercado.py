"""Contratos tabulares e calculos do mercado, independentes dos otimizadores."""

import csv
from io import BytesIO, StringIO

import numpy as np
import pandas as pd


ARQUIVOS = ("market_series.csv", "transactions.csv", "dlmp.csv", "flexibility.csv")
BASE = {
    "market_series.csv": ["node", "t", "bilateral_kw", "spot_kw", "spot_eur_mwh", "bilateral_eur_mwh"],
    "transactions.csv": ["node", "market", "energy_kwh", "price_eur_mwh", "cost_eur"],
    "dlmp.csv": ["node", "t", "spot_eur_mwh"],
    "flexibility.csv": ["node", "energy_shifted_kwh", "net_shift_kwh"],
}


def ler_csv_mercado(content, nome):
    if nome not in ARQUIVOS:
        raise ValueError("Nome de arquivo de mercado não reconhecido.")
    header = next(csv.reader(StringIO(content.decode("utf-8-sig"))), [])
    if len({column.strip() for column in header}) != len(header):
        raise ValueError("Cabeçalhos duplicados no CSV.")
    df = pd.read_csv(BytesIO(content), dtype=str, encoding="utf-8-sig")
    df.columns = df.columns.str.strip()
    if df.empty or df.columns.duplicated().any():
        raise ValueError("Tabela vazia ou com cabeçalhos duplicados.")
    required = list(BASE[nome])
    if nome == "dlmp.csv":
        calibrated = ["dlmp_eur_mwh", "adder_eur_mwh"]
        signals = ["dlmp_signal", "adder_signal"]
        required += _variante(df, calibrated, signals)
        if "lambda_raw" in df:
            required.append("lambda_raw")
    if nome == "flexibility.csv":
        required += _variante(df, ["value_eur", "dlmp_mean_eur", "dlmp_max_eur"],
                             ["value_signal", "dlmp_mean_signal", "dlmp_max_signal"])
    missing = [column for column in required if column not in df]
    if missing:
        raise ValueError("Colunas obrigatórias ausentes: " + ", ".join(missing))
    for column in ("node", "fase", "market"):
        if column in df:
            if df[column].isna().any() or df[column].str.strip().eq("").any():
                raise ValueError(f"{column}: identificador vazio.")
            df[column] = df[column].str.strip()
    if "fase" in df:
        df["fase"] = df.fase.str.upper()
        if not df.fase.isin(["A", "B", "C"]).all():
            raise ValueError("Fase deve ser A, B ou C.")
    if "market" in df:
        df["market"] = df.market.str.lower()
        if not df.market.isin(["bilateral", "spot"]).all():
            raise ValueError("Mercado deve ser bilateral ou spot.")
    numeric = [column for column in required if column not in ("node", "market")]
    for column in numeric:
        df[column] = pd.to_numeric(df[column], errors="coerce")
        if not np.isfinite(df[column]).all():
            raise ValueError(f"{column}: valor ausente, não numérico ou não finito.")
    if "t" in df:
        if not (df.t.ge(0) & df.t.eq(df.t.round())).all():
            raise ValueError("t deve conter índices inteiros não negativos.")
        df["t"] = df.t.astype(int)
    if "bilateral_kw" in df and df.bilateral_kw.lt(-1e-9).any():
        raise ValueError("Potência bilateral negativa: o contrato prevê somente compra bilateral.")
    if nome == "transactions.csv" and df.loc[df.market.eq("bilateral"), "energy_kwh"].lt(-1e-9).any():
        raise ValueError("Energia bilateral negativa: o contrato prevê somente compra bilateral.")
    if nome == "flexibility.csv":
        if df.energy_shifted_kwh.lt(0).any() or (df.net_shift_kwh.abs() > df.energy_shifted_kwh + 1e-6).any():
            raise ValueError("Flexibilidade incompatível: deslocamento absoluto deve ser não negativo e não inferior ao módulo do líquido.")
    keys = [column for column in ("node", "fase", "market", "t") if column in df]
    if df.duplicated(keys).any():
        raise ValueError("Há registros duplicados para " + ", ".join(keys))
    return df.sort_values(keys).reset_index(drop=True)


def _variante(df, calibrated, signals):
    has_calibrated, has_signal = any(column in df for column in calibrated), any(column in df for column in signals)
    if has_calibrated == has_signal:
        raise ValueError("Declare uma única variante de valoração: monetária ou _signal.")
    return calibrated if has_calibrated else signals


def coluna_valor(df, grupo):
    candidates = {"dlmp": ("dlmp_eur_mwh", "dlmp_signal"),
                  "flex": ("value_eur", "value_signal")}[grupo]
    column = next(column for column in candidates if column in df)
    return column, "EUR/MWh" if column == "dlmp_eur_mwh" else "EUR" if column == "value_eur" else "sinal não monetário"


def diagnosticar_mercado(tabelas, minutos=15):
    warnings = []
    node_sets = {name: set(df.node) for name, df in tabelas.items()}
    if len({frozenset(nodes) for nodes in node_sets.values()}) > 1:
        warnings.append("Os arquivos têm conjuntos diferentes de participantes; não há vínculo criptográfico que comprove uma mesma execução.")
    series = tabelas.get("market_series.csv")
    transactions = tabelas.get("transactions.csv")
    dlmp = tabelas.get("dlmp.csv")
    flexibility = tabelas.get("flexibility.csv")
    for name, df in tabelas.items():
        if "t" in df:
            keys = [column for column in ("node", "fase") if column in df]
            sequences = df.groupby(keys).t.apply(lambda values: tuple(sorted(values)))
            if sequences.nunique() > 1 or any(any(b-a != 1 for a, b in zip(values, values[1:])) for values in sequences):
                warnings.append(f"{name}: cobertura temporal irregular. Intervalos ausentes não serão interpolados nem preenchidos com zero.")
    if series is not None:
        for column in ("spot_eur_mwh", "bilateral_eur_mwh"):
            if series.groupby("t")[column].nunique().gt(1).any():
                warnings.append(f"{column}: há preços diferentes entre participantes no mesmo intervalo.")
    if series is not None and transactions is not None:
        calculated = resumo_contratos(series, minutos)
        compared = calculated.merge(transactions, on=["node", "market"], suffixes=("_calc", "_arquivo"), how="outer", indicator=True)
        if (compared._merge.ne("both").any() or
                not np.allclose(compared.energy_kwh_calc, compared.energy_kwh_arquivo, atol=1e-5, rtol=1e-7) or
                not np.allclose(compared.cost_eur_calc, compared.cost_eur_arquivo, atol=1e-5, rtol=1e-7)):
            warnings.append("Séries e transações divergem em energia ou custo para a duração escolhida. Os totais recalculados e os exportados permanecem separados.")
    if dlmp is not None:
        column, unit = coluna_valor(dlmp, "dlmp")
        adder = "adder_eur_mwh" if unit == "EUR/MWh" else "adder_signal"
        if not np.allclose(dlmp[column]-dlmp.spot_eur_mwh, dlmp[adder], atol=1e-5, rtol=1e-7):
            warnings.append("DLMP e adicional locacional não correspondem ao preço spot exportado.")
        if flexibility is not None:
            keys = ["node", "fase"] if "fase" in dlmp and "fase" in flexibility else ["node"]
            if ("fase" in dlmp) != ("fase" in flexibility):
                warnings.append("DLMP e flexibilidade têm granularidades de fase diferentes.")
            else:
                suffix = "eur" if unit == "EUR/MWh" else "signal"
                if f"dlmp_mean_{suffix}" not in flexibility:
                    warnings.append("DLMP e flexibilidade utilizam variantes de valoração diferentes.")
                else:
                    agg = dlmp.groupby(keys)[column].agg(["mean", "max"]).reset_index()
                    cmp = agg.merge(flexibility, on=keys, how="outer")
                    if not np.allclose(cmp['mean'], cmp[f"dlmp_mean_{suffix}"], atol=1e-5, rtol=1e-7) or not np.allclose(cmp['max'], cmp[f"dlmp_max_{suffix}"], atol=1e-5, rtol=1e-7):
                        warnings.append("As médias ou máximos de DLMP diferem dos valores exportados na flexibilidade.")
    return warnings


def resumo_contratos(series, minutos=15):
    if minutos <= 0:
        raise ValueError("Duração do intervalo deve ser positiva.")
    rows = []
    for node, data in series.groupby("node"):
        for market, power, price in (("bilateral", "bilateral_kw", "bilateral_eur_mwh"), ("spot", "spot_kw", "spot_eur_mwh")):
            p = data[power]
            rows.append({"node": node, "market": market,
                         "energy_kwh": float(p.sum()*minutos/60),
                         "compras_kwh": float(p.clip(lower=0).sum()*minutos/60),
                         "vendas_kwh": float(-p.clip(upper=0).sum()*minutos/60),
                         "cost_eur": float((p*data[price]).sum()*minutos/60/1000)})
    return pd.DataFrame(rows, columns=["node", "market", "energy_kwh", "compras_kwh", "vendas_kwh", "cost_eur"])


def filtrar_mercado(df, nodes=None, periodo=None, fases=None):
    result = df.copy()
    if nodes is not None:
        result = result[result.node.isin(nodes)]
    if periodo is not None and "t" in result:
        result = result[result.t.between(*periodo)]
    if fases is not None and "fase" in result:
        result = result[result.fase.isin(fases)]
    return result


def rotulo_intervalo(t, minutos=15):
    days, seconds = divmod(int(round(t * minutos * 60)), 86400)
    minutes, seconds = divmod(seconds, 60)
    prefix = f"D+{days} " if days else ""
    suffix = f":{seconds:02d}" if seconds else ""
    return f"{prefix}{minutes//60:02d}:{minutes%60:02d}{suffix}"
