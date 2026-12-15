"""Reconstrucao explicita do multiplicador segundo a conversao TTESO."""

import math

import numpy as np
import pandas as pd


def reconstruir_multiplicador(df, minutos_exportacao, ck_exportacao):
    for value in (minutos_exportacao, ck_exportacao):
        try:
            valid = not isinstance(value, bool) and math.isfinite(float(value)) and float(value) > 0
        except (ValueError, TypeError):
            valid = False
        if not valid:
            raise ValueError("Intervalo e Ck da exportação devem ser positivos e finitos.")
    column = "adder_signal" if "adder_signal" in df else "adder_eur_mwh"
    if column not in df:
        raise ValueError("Adicional locacional ausente.")
    values = pd.to_numeric(df[column], errors="coerce")
    if not np.isfinite(values).all():
        raise ValueError("Adicional locacional inválido para reconstrução de λ.")
    result = df.copy()
    # Exporter: adder = lambda * Ck / delta_t_h * 1000.
    result["lambda_raw"] = values * (float(minutos_exportacao) / 60) / (float(ck_exportacao) * 1000)
    return result
