"""Small arithmetic fixtures, no mail data, engine import or database access."""
import unittest
from summarize import matrix, wilson, distribution


class StatisticsChecks(unittest.TestCase):
    def test_wilson_published_edge_and_midpoint(self):
        # Standard 95% score-interval values, including zero/all successes.
        self.assertAlmostEqual(wilson(0, 10)[1], 0.2775327998628892)
        self.assertAlmostEqual(wilson(10, 10)[0], 0.7224672001371107)
        low, high = wilson(5, 10)
        self.assertAlmostEqual(low, 0.236593090512564)
        self.assertAlmostEqual(high, 0.763406909487436)

    def test_confusion_boundary_and_f1(self):
        # Scores exactly at the threshold count as alerts.
        rows=[dict(id=str(i),etiqueta=label,puntaje=score) for i,(label,score) in enumerate([
            ('sospechoso',25),('sospechoso',70),('sospechoso',24),
            ('legitimo',25),('legitimo',0),('legitimo',20)])]
        result=matrix(rows,25)
        self.assertEqual(result['matriz'],dict(TP=2,FN=1,FP=1,TN=2))
        self.assertAlmostEqual(result['recall']['valor'],2/3)
        self.assertAlmostEqual(result['falsos_positivos']['valor'],1/3)
        self.assertAlmostEqual(result['F1']['valor'],2/3)
        self.assertAlmostEqual(result['F1']['ic95'][0],0.26092852601938943)
        self.assertAlmostEqual(result['F1']['ic95'][1],0.9188961344199435)
        self.assertEqual(len(result['errores']),2)

    def test_absent_denominators_and_no_predictions(self):
        empty=matrix([],25)
        for name in ('recall','falsos_positivos','precision','exactitud','F1'):
            self.assertIsNone(empty[name]['valor'])
            self.assertIsNone(empty[name]['ic95'])
        positive=matrix([dict(id='fixture',etiqueta='sospechoso',puntaje=0)],25)
        self.assertIsNone(positive['falsos_positivos']['valor'])
        self.assertIsNone(positive['precision']['valor'])
        self.assertEqual(positive['F1']['valor'],0)
        self.assertGreater(positive['F1']['ic95'][1],0)

    def test_histogram_keeps_100_and_class_counts(self):
        rows=[dict(id='a',etiqueta='sospechoso',puntaje=100),
              dict(id='b',etiqueta='legitimo',puntaje=0)]
        result=distribution(rows)
        self.assertEqual(result['sospechoso']['histograma'][-1]['cantidad'],1)
        self.assertEqual(sum(b['cantidad'] for b in result['legitimo']['histograma']),1)
        self.assertEqual(result['cruce_FPR_FNR'][0]['FPR'],0)
        self.assertEqual(result['cruce_FPR_FNR'][0]['FNR'],0)


if __name__=='__main__':
    unittest.main()
