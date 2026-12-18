from io import BytesIO
import json
import math
from pathlib import Path
import unittest
from unittest.mock import patch

import pandas as pd

from test_comunicacao import registros
import test_mercado_zip as ziptests
from test_mercado_zip import pacote, zip_bytes
from utils.mercado_comunicacao import (
    INTERVALOS, SEGUNDOS, converter_tempo_comunicacao, preparar_comunicacao_mercado,
)
from utils.mercado_zip import ler_pacote_mercado


def comunicacao(raw=None):
    if raw is None:
        raw = registros()
    return {"results_comunicacao.csv": raw.to_csv(index=False).encode()}


def pacote_comunicacao(files=None):
    files = comunicacao() if files is None else files
    return pacote() + [("OpenTES_saidas_TSDQ/comunicacao/"+name, value) for name, value in files.items()]


class MercadoComunicacaoTest(unittest.TestCase):
    def test_time_conversion_preserves_originals_and_telemetry(self):
        raw = registros()
        before = raw.copy(deep=True)
        seconds = converter_tempo_comunicacao(raw)
        intervals = converter_tempo_comunicacao(raw, INTERVALOS, 15)
        self.assertEqual(seconds.Tempo.max(), 1)
        self.assertEqual(intervals.Tempo.max(), 900)
        pd.testing.assert_frame_equal(raw, before)
        a = preparar_comunicacao_mercado(comunicacao(), SEGUNDOS)
        b = preparar_comunicacao_mercado(comunicacao(), INTERVALOS, 15)
        for key, value in a.indicadores.items():
            if isinstance(value, float) and math.isnan(value):
                self.assertTrue(math.isnan(b.indicadores[key]))
            else:
                self.assertEqual(value, b.indicadores[key])
        self.assertEqual(b.mensagens.Tempo.max(), 900)
        self.assertEqual(b.originais.Tempo.astype(float).max(), 1)

    def test_invalid_time_bases_and_durations(self):
        for duration in (0, -1, float("inf"), float("nan"), None, True, "bad"):
            with self.subTest(duration=duration), self.assertRaises(ValueError):
                converter_tempo_comunicacao(registros(), INTERVALOS, duration)
        for time in (-1, float("inf"), float("nan"), "bad", .5):
            raw = registros().astype({"Tempo": object})
            raw.loc[0, "Tempo"] = time
            with self.subTest(time=time), self.assertRaises(ValueError):
                converter_tempo_comunicacao(raw, INTERVALOS)
        with self.assertRaises(ValueError):
            converter_tempo_comunicacao(registros(), "automatico")

    def test_invalid_primary_data_is_rejected(self):
        for files in ({}, {"results_comunicacao.csv": b"x\n1\n"},
                      {"results_comunicacao.csv": b"Tempo,Tempo,Origem,Atributo,Valor\n0,0,a,status,ok\n"},
                      comunicacao(pd.concat([registros(), registros().iloc[:1]]))):
            with self.assertRaises(ValueError):
                preparar_comunicacao_mercado(files)

    def test_missing_telemetry_is_not_zero_or_fabricated(self):
        raw = registros()
        raw.loc[raw.Atributo.eq("jitters_out"), "Valor"] = "nan"
        result = preparar_comunicacao_mercado(comunicacao(raw))
        self.assertTrue(result.mensagens.Jitter.isna().all())
        self.assertTrue(math.isnan(result.indicadores["jitter_medio"]))
        self.assertTrue(result.mensagens.Tecnologia.eq("Não identificada").all())
        self.assertTrue(result.avisos)

    def test_optional_metadata_and_raw_tables_do_not_replace_metrics(self):
        files = comunicacao()
        files.update({
            "config.json": b'{"topologia":"malha"}',
            "links.json": b'[{"origem":"a","destino":"b","tipo":"6TiSCH"}]',
            "posicoes.json": b'[{"id":"a","x":0,"y":0},{"id":"b","x":1,"y":1}]',
            "msg_trace.csv": b'wall_time,t,bytes\n123,,100\n',
            "tscc_links.csv": b'name_i,name_j,adjacent\na,b,0\n',
        })
        result = preparar_comunicacao_mercado(files)
        self.assertTrue(result.mensagens.Tecnologia.eq("6TiSCH").all())
        self.assertEqual(set(result.adicionais), {"msg_trace.csv", "tscc_links.csv"})
        self.assertEqual(result.indicadores["mensagens"], 2)
        files["links.json"] = b'{"invalido":true}'
        files["msg_trace.csv"] = b'x,x\n1,2\n'
        result = preparar_comunicacao_mercado(files)
        self.assertEqual(result.indicadores["mensagens"], 2)
        self.assertNotIn("msg_trace.csv", result.adicionais)
        self.assertTrue(any("links.json" in item for item in result.avisos))

    def test_raw_copies_not_read_but_still_validated(self):
        files = pacote_comunicacao() + [
            ('OpenTES_saidas_TSDQ/bruto/transactions.csv', b'not a table'),
            ('OpenTES_saidas_TSDQ/bruto/mercado/transactions.csv', b'not a table'),
            ('OpenTES_saidas_TSDQ/bruto/configuracao.env', b'do not read'),
        ]
        from utils.mercado_zip import _ler_membro
        read = []
        def reader(archive, info):
            read.append(info.filename)
            return _ler_membro(archive, info)
        with patch('utils.mercado_zip._ler_membro', side_effect=reader):
            result = ler_pacote_mercado(zip_bytes(files))
        self.assertEqual(len(result.comerciais), 4)
        self.assertEqual(result.comunicacao, comunicacao())
        self.assertFalse(any('/bruto/' in name for name in read))
        with self.assertRaises(ValueError):
            ler_pacote_mercado(zip_bytes(files+[('OpenTES_saidas_TSDQ/bruto/../escape', b'bad')]))

    def test_communication_only_and_ambiguous_runs(self):
        files = [('comunicacao/'+name, content) for name, content in comunicacao().items()]
        result = ler_pacote_mercado(zip_bytes(files))
        self.assertEqual(result.comunicacao, comunicacao())
        self.assertFalse(result.comerciais)
        with self.assertRaisesRegex(ValueError, 'mais de uma'):
            ler_pacote_mercado(zip_bytes(pacote()+files))


class MercadoComunicacaoPaginaTest(unittest.TestCase):
    def app(self, content):
        return ziptests.MercadoZipPaginaTest().app(content, area="Comunicação")

    def test_complete_package_keeps_other_analyses_and_time_is_explicit(self):
        app = self.app(zip_bytes(pacote_comunicacao()))
        self.assertFalse(app.exception)
        self.assertFalse(app.error)
        self.assertFalse(app.tabs)
        mode = next(r for r in app.radio if r.label == "Visualização da comunicação")
        self.assertEqual(mode.value, "Visão geral")
        self.assertFalse(app.get("plotly_chart"))
        self.assertFalse(app.get("arrow_data_frame"))
        self.assertIn("Latência P95", [m.label for m in app.metric])
        self.assertNotIn("Custo líquido (EUR)", [m.label for m in app.metric])
        mode.set_value("Investigar").run()
        reference = next(r for r in app.radio if r.label == "Referência de Tempo")
        self.assertEqual(reference.value, "Não informada")
        self.assertFalse(any(s.label == "Período da comunicação (s)" for s in app.select_slider))
        reference.set_value(INTERVALOS).run()
        self.assertFalse(app.exception)
        self.assertEqual(next(s.value for s in app.select_slider if s.label == "Período da comunicação (s)"), (0, 900))
        app.number_input(key=reference.key.replace("referencia", "duracao")).set_value(5).run()
        self.assertFalse(app.exception)
        self.assertEqual(next(s.value for s in app.select_slider if s.label == "Período da comunicação (s)"), (0, 300))
        app.radio(key=mode.key).set_value("Dados e metodologia").run()
        self.assertFalse(app.get("plotly_chart"))
        self.assertFalse(app.get("arrow_data_frame"))
        source = next(s for s in app.selectbox if s.label == "Fonte ou detalhamento")
        self.assertEqual(source.value, "results_comunicacao.csv")
        next(c for c in app.checkbox if c.label == "Exibir prévia do arquivo").check().run()
        self.assertEqual(len(app.dataframe), 1)
        self.assertLessEqual(len(app.dataframe[0].value), 25)
        app.radio(key=mode.key).set_value("Investigar").run()
        self.assertEqual(len(app.get("plotly_chart")), 1)
        # Unrelated commercial changes must retain the communication settings.
        ziptests.selecionar_area(app, "Mercado transativo")
        next(n for n in app.number_input if n.label == "Duração do intervalo (min)").set_value(10).run()
        self.assertEqual(app.metric[3].value, '0,08')
        ziptests.selecionar_area(app, "Comunicação")
        self.assertEqual(next(r.value for r in app.radio if r.label == "Referência de Tempo"), INTERVALOS)
        self.assertEqual(next(n.value for n in app.number_input if n.label == "Duração do intervalo da comunicação (min)"), 5)

    def test_malformed_communication_does_not_break_market_or_electrical(self):
        app = self.app(zip_bytes(pacote_comunicacao({'results_comunicacao.csv':b'bad\n1\n'})))
        self.assertFalse(app.exception)
        self.assertTrue(app.error)
        ziptests.selecionar_area(app, "Mercado transativo")
        self.assertEqual(app.metric[3].value, '0,12')
        ziptests.selecionar_area(app, "Sistema elétrico")
        self.assertIn('Cenário elétrico', [s.label for s in app.selectbox])

    def test_missing_messages_no_packets_and_empty_filters(self):
        app = self.app(zip_bytes(pacote_comunicacao(comunicacao(registros(messages=False)))))
        self.assertFalse(app.exception)
        app = self.app(zip_bytes(pacote_comunicacao()))
        next(r for r in app.radio if r.label == "Visualização da comunicação").set_value("Investigar").run()
        next(t for t in app.toggle if t.label == "Todos os nós receptores da comunicação").set_value(False).run()
        self.assertFalse(app.exception)
        self.assertTrue(any('Nenhuma mensagem' in info.value for info in app.info))
        next(r for r in app.radio if r.label == "Entrada da simulação").set_value('Arquivos avulsos').run()
        self.assertFalse(app.exception)
        self.assertFalse(any(r.label == 'Referência de Tempo' for r in app.radio))


if __name__ == '__main__':
    unittest.main()
