"""Validação das referências temporais declaradas no pacote TTESO."""

from dataclasses import dataclass
import json
import re

import pandas as pd


@dataclass(frozen=True)
class ReferenciaTemporal:
    passo_s: int | None = None
    intervalos: int | None = None
    inicio: pd.Timestamp | None = None
    date_inicio: bool = False
    comunicacao_segundos: bool = False
    comunicacao_inicio: bool = False
    inicio_operacao_t: int | None = None

    @property
    def minutos(self):
        return self.passo_s / 60 if self.passo_s is not None else None

    @property
    def grade_declarada(self):
        return self.passo_s is not None and self.intervalos is not None and self.inicio is not None and self.date_inicio


def _inteiro(value, minimo, maximo=None):
    if (type(value) in (int, float) and value >= minimo
            and (maximo is None or value <= maximo)
            and (type(value) is int or value.is_integer())):
        return int(value)
    return None


def ler_referencia_temporal(texto):
    if texto is None:
        return ReferenciaTemporal(), ()
    try:
        data = json.loads(texto)
    except (ValueError, RecursionError):
        return ReferenciaTemporal(), ("metadados.json inválido; os controles de tempo permanecem manuais.",)
    if not isinstance(data, dict):
        return ReferenciaTemporal(), ("metadados.json deve conter um objeto JSON.",)
    if "referencia_temporal" not in data:
        return ReferenciaTemporal(), ()
    ref = data["referencia_temporal"]
    if not isinstance(ref, dict):
        return ReferenciaTemporal(), ("referencia_temporal inválida no metadados.json.",)

    warnings = []
    step = _inteiro(ref.get("passo_s"), 1, 86400)
    count = _inteiro(ref.get("intervalos"), 1)
    if "passo_s" in ref and step is None:
        warnings.append("passo_s inválido: informe de 1 a 86400 segundos inteiros.")
    if "intervalos" in ref and count is None:
        warnings.append("Número de intervalos inválido no metadados.json.")
    start = None
    if "inicio" in ref:
        try:
            value = ref["inicio"]
            if not isinstance(value, str) or not re.match(r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}", value):
                raise ValueError
            start = pd.Timestamp(value)
            if pd.isna(start):
                raise ValueError
            start = start.as_unit("ns")
        except (ValueError, OverflowError):
            warnings.append("Data de início inválida no metadados.json.")
    date_start = ref.get("date_marca") == "inicio_do_intervalo"
    if "date_marca" in ref and not date_start:
        warnings.append("date não foi declarado como início do intervalo; os recortes elétrico e comercial não serão vinculados.")

    com = ref.get("tempo_comunicacao")
    seconds = (isinstance(com, dict) and com.get("arquivo") == "comunicacao/results_comunicacao.csv"
               and com.get("coluna") == "Tempo" and com.get("unidade") == "s")
    if "tempo_comunicacao" in ref and not seconds:
        warnings.append("Unidade em segundos não confirmada para a coluna Tempo da comunicação; selecione a referência manualmente.")
    operation = _inteiro(ref.get("inicio_fase_operacao_t"), 0, count - 1 if count else None)
    return ReferenciaTemporal(step, count, start, date_start, seconds,
                              seconds and com.get("marca") == "inicio_do_intervalo", operation), tuple(warnings)


def indices_compativeis(ref, indices):
    return ref.intervalos is None or all(0 <= index < ref.intervalos for index in indices)


def cadencia_eletrica_compativel(ref, tempos):
    """Só aceita uma grade completa e idêntica, sem arredondar ou inferir datas."""
    if not ref.grade_declarada:
        return False
    dates = pd.DatetimeIndex(tempos).unique().sort_values()
    if len(dates) != ref.intervalos:
        return False
    try:
        expected = pd.date_range(ref.inicio, periods=len(dates), freq=pd.Timedelta(seconds=ref.passo_s))
    except (ValueError, OverflowError):
        return False
    return dates.equals(expected)


def tempos_comunicacao_compativeis(ref, tempos):
    if ref.passo_s is None or not ref.comunicacao_inicio:
        return True
    return all(tempo % ref.passo_s == 0
               and (ref.intervalos is None or tempo / ref.passo_s < ref.intervalos) for tempo in tempos)
