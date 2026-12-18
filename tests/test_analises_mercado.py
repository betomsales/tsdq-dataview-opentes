from io import BytesIO
import json
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd
from PIL import Image

from components.analises_comunicacao_mercado import figura_distribuicao, figura_volume, figura_pares_radio
from components.graficos_mercado import figura_composicao_eletrica, figura_multiplicador
from test_mercado import arquivos, caso
from test_comunicacao import registros
from test_mercado_comunicacao import comunicacao, pacote_comunicacao
import test_mercado_zip as ziptests
from test_mercado_zip import pacote, zip_bytes
from utils.analises_comunicacao_mercado import (
    NAO_DECLARADO, catalogar_mensagens, distribuicao_empirica, preparar_pares_radio, resumo_ciclos_rastreio,
)
from utils.mercado import ler_csv_mercado
from utils.mercado_eletrico import compor_potencias, ler_caso_eletrico
from utils.mercado_figuras import validar_figura_png
from utils.mercado_sinais import reconstruir_multiplicador
from utils.mercado_zip import ler_pacote_mercado


def png():
    result = BytesIO()
    Image.new('RGB', (32, 20), '#1F77B4').save(result, format='PNG')
    return result.getvalue()


def radio():
    return pd.DataFrame({'name_i': ['a', 'a'], 'name_j': ['b', 'c'], 'distance_m': [10, 500],
                         'per': [0, 1], 'adjacent': [1, 0]})


class AnalisesComunicacaoTest(unittest.TestCase):
    def test_stage_and_cycle_are_explicit_not_inferred_from_time(self):
        raw = pd.DataFrame({'Tempo': [0, 0, 900, 900], 'Mensagem': [
            json.dumps({'fase': 'operacao', 'ciclo': 'ciclo1_AC_AP'}),
            json.dumps({'fase': 'negociacao'}), '{}', 'invalid']})
        original = raw.copy(deep=True)
        result = catalogar_mensagens(raw)
        self.assertEqual(result.Etapa.tolist(), ['Operação', 'Negociação', NAO_DECLARADO, NAO_DECLARADO])
        self.assertEqual(result.Ciclo.iloc[0], 'ciclo1_AC_AP')
        pd.testing.assert_frame_equal(raw, original)
        self.assertTrue(catalogar_mensagens(raw.iloc[:0]).empty)

    def test_cdf_keeps_zero_repetitions_and_ignores_missing(self):
        values, cumulative = distribuicao_empirica(pd.Series([np.nan, 2, 0, 2, -1, np.inf]))
        np.testing.assert_array_equal(values, [0, 2, 2])
        np.testing.assert_allclose(cumulative, [1/3, 2/3, 1])
        self.assertEqual(len(distribuicao_empirica(pd.Series([np.nan]))[0]), 0)

    def test_histogram_cdf_and_time_counts_use_only_received_samples(self):
        messages = pd.DataFrame({'Latencia': [0, .1, np.nan], 'Tempo': [0, 0, 900]})
        figure = figura_distribuicao(messages, 'Latencia')
        np.testing.assert_array_equal(figure.data[0].x, [0, 100])
        self.assertEqual(figure.layout.xaxis.title.text, 'Latência (ms)')
        self.assertAlmostEqual((1 - figure.layout.title.y) * figure.layout.height, 42)
        self.assertGreaterEqual(figure.layout.margin.t, 100)
        volume = figura_volume(messages, 3)
        self.assertEqual(sum(volume.data[0].y), 3)
        self.assertEqual(volume.data[1].y[-1], 3)

    def test_radio_pairs_do_not_become_active_links(self):
        raw = radio()
        result = preparar_pares_radio(raw)
        self.assertEqual(result.Enlace.tolist(), ['Adjacente', 'Somente avaliado'])
        self.assertEqual(sum(len(trace.x) for trace in figura_pares_radio(result).data), 2)
        self.assertNotIn('Enlace', raw)
        for column, value in [('distance_m', -1), ('per', 1.1), ('per', np.nan), ('adjacent', 2)]:
            invalid = raw.astype(object)
            invalid.loc[0, column] = value
            with self.subTest(column=column), self.assertRaises(ValueError):
                preparar_pares_radio(invalid)
        with self.assertRaises(ValueError):
            preparar_pares_radio(raw.drop(columns='per'))

    def test_trace_counts_drop_and_unknown_cycle_without_inventing_stage(self):
        trace = pd.DataFrame({'ciclo': ['c1', 'c1', None], 'dropped': ['0', '1', '0'], 't': [1, 1, None]})
        result = resumo_ciclos_rastreio(trace)
        self.assertEqual(result.Enviadas.sum(), 3)
        self.assertEqual(result.Entregues.sum(), 2)
        self.assertEqual(result.Descartadas.sum(), 1)
        self.assertIn(NAO_DECLARADO, result.Ciclo.tolist())
        self.assertNotIn('Etapa', result)
        trace.loc[0, 'dropped'] = 'bad'
        with self.assertRaises(ValueError):
            resumo_ciclos_rastreio(trace)


class SinaisComposicaoTest(unittest.TestCase):
    def test_lambda_uses_adder_not_dlmp_and_preserves_original(self):
        source = ler_csv_mercado(arquivos()['dlmp.csv'], 'dlmp.csv')
        result = reconstruir_multiplicador(source, 15, 1)
        np.testing.assert_allclose(result.lambda_raw, [0, -.0025])
        self.assertNotIn('lambda_raw', source)
        self.assertIn('separado do DLMP', figura_multiplicador(result, 15).layout.title.text)
        monetary = source.rename(columns={'dlmp_signal': 'dlmp_eur_mwh', 'adder_signal': 'adder_eur_mwh'})
        np.testing.assert_allclose(reconstruir_multiplicador(monetary, 30, 2).lambda_raw, result.lambda_raw)
        for value in (0, -1, True, None, np.nan, np.inf):
            with self.subTest(value=value), self.assertRaises(ValueError):
                reconstruir_multiplicador(source, 15, value)
            with self.assertRaises(ValueError):
                reconstruir_multiplicador(source, value, 1)

    def test_optional_raw_lambda_is_validated(self):
        df = ler_csv_mercado(arquivos()['dlmp.csv'], 'dlmp.csv').assign(lambda_raw=[0, -3.])
        result = ler_csv_mercado(df.to_csv(index=False).encode(), 'dlmp.csv')
        self.assertEqual(result.lambda_raw.tolist(), [0, -3])
        df.loc[0, 'lambda_raw'] = np.inf
        with self.assertRaises(ValueError):
            ler_csv_mercado(df.to_csv(index=False).encode(), 'dlmp.csv')

    def test_operational_composition_is_not_planning_and_keeps_missing(self):
        powers = ler_caso_eletrico(*caso()).potencias.assign(Cenário='Baseline')
        original = powers.copy(deep=True)
        result = compor_potencias(powers)
        self.assertEqual(result['Total operacional'].tolist(), [3, 2, 4])
        self.assertEqual(result.Armazenamento.tolist(), [1, -1, 0])
        pd.testing.assert_frame_equal(powers, original)
        powers.loc[powers.elemento.eq('Port_1_1') & powers.Tempo.eq(powers.Tempo.min()), 'kW'] = np.nan
        result = compor_potencias(powers)
        self.assertTrue(pd.isna(result['Total operacional'].iloc[0]))
        missing = compor_potencias(powers[powers.tipo.eq('Demanda líquida')])
        self.assertTrue(missing['Total operacional'].isna().all())
        self.assertTrue(missing.Armazenamento.isna().all())
        self.assertFalse(figura_composicao_eletrica(missing).data[0].connectgaps)

    def test_network_composition_requires_every_element_and_excludes_unbound(self):
        p = ler_caso_eletrico(*caso()).potencias.assign(Cenário='Baseline')
        second = p.assign(node='2', elemento=p.elemento+'second')
        second = second.drop(second.index[0])
        unbound = p.assign(node='Não vinculada', elemento=p.elemento+'unbound', kW=10000.)
        result = compor_potencias(pd.concat([p, second, unbound]), por_barra=False)
        self.assertTrue(pd.isna(result['Total operacional'].iloc[0]))
        self.assertEqual(result['Total operacional'].iloc[1], 4)


class FigurasMercadoTest(unittest.TestCase):
    def test_png_bytes_and_inventory_are_kept_and_raw_copies_ignored(self):
        content = png()
        result = ler_pacote_mercado(zip_bytes(pacote()+[
            ('OpenTES_saidas_TSDQ/figuras/tensao_operacao.png', content),
            ('OpenTES_saidas_TSDQ/bruto/figuras/ignore.png', content)]))
        self.assertEqual(result.figuras, {'tensao_operacao.png': content})
        self.assertTrue(any(item['Uso'] == 'Figura exportada' for item in result.inventario))

    def test_invalid_png_is_local_warning_and_pixel_size_is_bounded(self):
        for payload in (b'not png', png()[:30]):
            with self.assertRaises(ValueError):
                validar_figura_png(payload)
        with patch('utils.mercado_figuras.MAX_PNG_PIXELS', 1), self.assertRaises(ValueError):
            validar_figura_png(png())
        with patch('utils.mercado_figuras.MAX_PNG_BYTES', 1), self.assertRaises(ValueError):
            validar_figura_png(png())
        result = ler_pacote_mercado(zip_bytes(pacote()+[('OpenTES_saidas_TSDQ/figuras/a.png', b'invalid')]))
        self.assertEqual(len(result.comerciais), 4)
        self.assertFalse(result.figuras)
        self.assertTrue(any('Figura não aplicada' in warning for warning in result.avisos))

    def test_figure_paths_participate_in_run_and_safety_checks(self):
        for name in ('other/figuras/a.png', 'OpenTES_saidas_TSDQ/figuras/../a.png'):
            with self.assertRaises(ValueError):
                ler_pacote_mercado(zip_bytes(pacote()+[(name, png())]))


class AnalisesMercadoPaginaTest(unittest.TestCase):
    def test_gallery_on_demand_and_conditional_lambda(self):
        app = ziptests.MercadoZipPaginaTest().app(
            zip_bytes(pacote()+[('OpenTES_saidas_TSDQ/figuras/a.png', png())]), area='Mercado transativo')
        self.assertFalse(app.exception)
        self.assertFalse(app.error)
        self.assertFalse(app.tabs)
        self.assertFalse(any(s.label == 'Figuras da execução' for s in app.multiselect))
        next(w for w in app.toggle if w.label.startswith('Consultar arquivos')).set_value(True).run()
        self.assertTrue(any(s.label == 'Figuras da execução' for s in app.multiselect))
        next(r for r in app.radio if r.label == 'Resultados comerciais').set_value('Flexibilidade e sinais').run()
        next(c for c in app.checkbox if c.label == 'Confirmar a conversão TTESO para reconstruir λ').check().run()
        self.assertFalse(app.exception)
        self.assertFalse(app.error)
        ziptests.selecionar_area(app, "Sistema elétrico")
        next(r for r in app.radio if r.label == 'Visualização do sistema elétrico').set_value('Comparar cenários').run()
        next(r for r in app.radio if r.label == 'Abrangência da composição').set_value('Rede completa').run()
        self.assertFalse(app.exception)

    def test_radio_trace_and_empty_filters_do_not_break_other_tabs(self):
        raw = registros()
        mask = raw.Atributo.eq('val_out')
        raw.loc[mask, 'Valor'] = raw.loc[mask, 'Valor'].map(
            lambda value: json.dumps({**json.loads(value), 'fase': 'operacao', 'ciclo': 'ciclo1_AC_AP'}))
        files = comunicacao(raw)
        files['tscc_links.csv'] = radio().to_csv(index=False).encode()
        files['msg_trace.csv'] = b'ciclo,dropped\nc1,0\nc1,1\n'
        app = ziptests.MercadoZipPaginaTest().app(zip_bytes(pacote_comunicacao(files)), area='Comunicação')
        self.assertFalse(app.exception)
        self.assertFalse(app.error)
        next(r for r in app.radio if r.label == 'Visualização da comunicação').set_value('Investigar').run()
        next(r for r in app.radio if r.label == 'Referência de Tempo').set_value('Segundos').run()
        self.assertFalse(app.exception)
        next(s for s in app.multiselect if s.label == 'Etapas declaradas').set_value([]).run()
        self.assertFalse(app.exception)
        ziptests.selecionar_area(app, "Mercado transativo")
        self.assertEqual(app.metric[3].value, '0,12')

    def test_radio_without_primary_telemetry_and_invalid_optional_tables(self):
        files = {'tscc_links.csv': radio().to_csv(index=False).encode(), 'msg_trace.csv': b'ciclo,dropped\nc1,bad\n'}
        app = ziptests.MercadoZipPaginaTest().app(zip_bytes(pacote_comunicacao(files)), area='Comunicação')
        self.assertFalse(app.exception)
        self.assertFalse(app.error)
        self.assertTrue(any(n.label == 'Distância máxima dos pares (m)' for n in app.number_input))
        analysis = next(s for s in app.selectbox if s.label == 'Análise de comunicação')
        self.assertEqual(analysis.value, 'radio')
        self.assertFalse(any('dropped' in w.value for w in app.warning))
        analysis.set_value('rastreio').run()
        self.assertFalse(app.exception)
        self.assertTrue(any('dropped' in w.value for w in app.warning))
        ziptests.selecionar_area(app, "Mercado transativo")
        self.assertEqual(app.metric[3].value, '0,12')


if __name__ == '__main__':
    unittest.main()
