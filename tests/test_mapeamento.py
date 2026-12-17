import unittest

from components.graficos_comunicacao import _format, _format_duration
from utils.mapeamento import carregar_mapeamento, mapear_colunas


class MapeamentoTest(unittest.TestCase):
    def test_active_power_preserves_class_and_source_unit(self):
        expected = {
            "DSS-0.Load-Load_671-P_kw": ("Potência de elemento Load (OpenDSS)", "Load_671", "kW"),
            "DSS-0.Load-Port_671-P_kw": ("Potência de elemento Load (OpenDSS)", "Port_671", "kW"),
            "DSS-0.Generator-PV_1-P_kw": ("Potência do Gerador (MW)", "PV_1", "kW"),
            "Gen_0-P_MW": ("Potência do Gerador (MW)", "Gen_0", "MW"),
            "LV2.101 Bus 19-P_MW": ("Potência Ativa da Rede (MW)", "LV2.101 Bus 19", "MW"),
            "Equipamento_01-P_kw": ("Potência ativa sem classe identificada", "Equipamento_01", "kW"),
        }
        result = mapear_colunas(expected, carregar_mapeamento())
        self.assertEqual({col: (item["tipo"], item["elemento"], item["unidade_detectada"])
                          for col, item in result.items()}, expected)


class FormatoComunicacaoTest(unittest.TestCase):
    def test_card_format_uses_local_separators_and_readable_units(self):
        self.assertEqual(_format(2991, decimals=0), "2.991")
        self.assertEqual(_format_duration(12.569, "µs"), "12,57 s")
        self.assertEqual(_format_duration(.005, "µs"), "5,00 ms")
        self.assertEqual(_format_duration(.0001, "µs"), "100,00 µs")
        self.assertEqual(_format_duration(float("nan"), "ms"), "N/D")
