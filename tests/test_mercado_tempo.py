import json
import unittest

import pandas as pd

from test_mercado_comunicacao import comunicacao, pacote_comunicacao
import test_mercado_zip as ziptests
from test_comunicacao import registros
from utils.mercado import rotulo_intervalo
from utils.mercado_tempo import (
    cadencia_eletrica_compativel, indices_compativeis, ler_referencia_temporal,
    tempos_comunicacao_compativeis,
)


def metadados(**overrides):
    ref = {
        "passo_s": 900.0, "intervalos": 3, "inicio": "2026-01-01 00:00:00",
        "date_marca": "inicio_do_intervalo", "inicio_fase_operacao_t": 1,
        "tempo_comunicacao": {
            "arquivo": "comunicacao/results_comunicacao.csv", "coluna": "Tempo",
            "unidade": "s", "marca": "inicio_do_intervalo",
        },
    }
    ref.update(overrides)
    return json.dumps({"execucao": "Execução fictícia · verificação", "referencia_temporal": ref})


class MercadoTempoTest(unittest.TestCase):
    def test_declared_units_and_no_relative_or_inferred_dates(self):
        ref, warnings = ler_referencia_temporal(metadados())
        self.assertFalse(warnings)
        self.assertEqual(ref.minutos, 15)
        self.assertTrue(ref.comunicacao_segundos)
        self.assertTrue(ref.grade_declarada)
        for invalid in ("now", "NaT"):
            invalid_ref, warnings = ler_referencia_temporal(metadados(inicio=invalid))
            self.assertIsNone(invalid_ref.inicio)
            self.assertTrue(warnings)
        missing, _ = ler_referencia_temporal('{"referencia_temporal":{"passo_s":900}}')
        self.assertFalse(missing.comunicacao_segundos)
        self.assertFalse(missing.grade_declarada)
        wrong, warnings = ler_referencia_temporal(metadados(tempo_comunicacao={"unidade": "s"}))
        self.assertFalse(wrong.comunicacao_segundos)
        self.assertTrue(warnings)

    def test_exact_grid_and_distinct_phase_declaration(self):
        ref, _ = ler_referencia_temporal(metadados())
        dates = pd.date_range("2026-01-01", periods=3, freq="15min")
        self.assertTrue(cadencia_eletrica_compativel(ref, dates))
        self.assertFalse(cadencia_eletrica_compativel(ref, dates[1:]))
        self.assertFalse(cadencia_eletrica_compativel(ref, dates + pd.Timedelta(seconds=1)))
        self.assertTrue(indices_compativeis(ref, [0, 2]))
        self.assertFalse(indices_compativeis(ref, [0, 3]))
        self.assertTrue(tempos_comunicacao_compativeis(ref, [0, 1800]))
        self.assertFalse(tempos_comunicacao_compativeis(ref, [0, 899]))
        self.assertFalse(tempos_comunicacao_compativeis(ref, [0, 2700]))
        self.assertEqual(ref.inicio_operacao_t, 1)

    def test_fractional_minutes_keep_seconds_in_the_relative_clock(self):
        self.assertEqual(rotulo_intervalo(1, .5), "00:00:30")

    def app(self, text):
        raw = registros()
        raw["Tempo"] = raw.Tempo.astype(float) * 900
        files = pacote_comunicacao(comunicacao(raw))
        files.append(("OpenTES_saidas_TSDQ/metadados.json", text.encode()))
        return ziptests.MercadoZipPaginaTest().app(ziptests.zip_bytes(files))

    def test_explicit_seconds_and_optional_electrical_filter(self):
        app = self.app(metadados())
        self.assertFalse(app.exception)
        self.assertFalse(app.error)
        ziptests.selecionar_area(app, "Comunicação")
        self.assertTrue(any(t.value == "Execução declarada no pacote: Execução fictícia · verificação"
                            for t in app.get("text")))
        next(r for r in app.radio if r.label == "Visualização da comunicação").set_value("Investigar").run()
        self.assertEqual(next(r.value for r in app.radio if r.label == "Referência de Tempo"), "Segundos")
        self.assertEqual(next(s.value for s in app.select_slider if s.label == "Período da comunicação (s)"), (0, 900))
        ziptests.selecionar_area(app, "Mercado transativo")
        next(s for s in app.select_slider if s.label == "Período comercial").set_value((1, 1)).run()
        ziptests.selecionar_area(app, "Sistema elétrico")
        next(r for r in app.radio if r.label == "Visualização do sistema elétrico").set_value("Comparar cenários").run()
        checkbox = next(c for c in app.checkbox if c.label == "Usar período comercial na comparação elétrica")
        self.assertFalse(checkbox.value)
        app.checkbox(key=checkbox.key).check().run()
        self.assertFalse(app.exception)
        self.assertFalse(any(s.label == "Período elétrico" for s in app.select_slider))
        self.assertTrue(any("t = 1 → 2026-01-01 00:15:00" in c.value for c in app.caption))
        ziptests.selecionar_area(app, "Comunicação")
        self.assertEqual(next(s.value for s in app.select_slider if s.label == "Período da comunicação (s)"), (0, 900))
        ziptests.selecionar_area(app, "Mercado transativo")
        next(n for n in app.number_input if n.label == "Duração do intervalo (min)").set_value(10).run()
        ziptests.selecionar_area(app, "Sistema elétrico")
        self.assertFalse(app.exception)
        self.assertTrue(any(s.label == "Período elétrico" for s in app.select_slider))

    def test_incompatible_electrical_grid_keeps_independent_period(self):
        app = self.app(metadados(passo_s=600))
        self.assertFalse(app.exception)
        self.assertFalse(app.error)
        next(r for r in app.radio if r.label == "Visualização do sistema elétrico").set_value("Comparar cenários").run()
        self.assertTrue(any("Datas elétricas incompatíveis" in w.value for w in app.warning))
        self.assertTrue(any(s.label == "Período elétrico" for s in app.select_slider))
        self.assertFalse(any(c.label == "Usar período comercial na comparação elétrica" for c in app.checkbox))
        ziptests.selecionar_area(app, "Comunicação")
        self.assertTrue(any("instantes de comunicação divergem" in w.value for w in app.warning))
        ziptests.selecionar_area(app, "Mercado transativo")
        self.assertEqual(next(n.value for n in app.number_input if n.label == "Duração do intervalo (min)"), 10)
