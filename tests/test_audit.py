import unittest
from research_v3.audit import audit, classify


class AuditTest(unittest.TestCase):
    def setUp(self):
        self.row = dict(id='a',group='abstain',expected='abstain',decision='answer',
                        passed=False,rubricResults=[])
        self.report = dict(cases=[self.row],summary=dict(cases=1,strictPassed=0,
                                                         abstainCases=1,abstainCorrect=0))

    def test_failed_abstention(self):
        self.assertEqual(audit(self.report)['counts'],{'应拒答却作答':1})

    def test_protocol_errors_are_not_abstentions(self):
        for kind,label in [('protocol','格式错误'),('evidence','引文错误'),('upstream','调用失败')]:
            self.assertEqual(classify(dict(self.row,failureKind=kind)),label)

    def test_distinct_answer_failures(self):
        row=dict(self.row,expected='answered')
        self.assertEqual(classify(dict(row,decision='abstain')),'应答却拒答')
        row['rubricResults']=[dict(covered=True,grounded=False)]
        self.assertEqual(classify(row),'要点缺少依据')
        row['rubricResults'][0]['covered']=False
        self.assertEqual(classify(row),'要点遗漏')

    def test_reject_summary_drift(self):
        self.report['summary']['strictPassed']=1
        with self.assertRaises(ValueError):
            audit(self.report)

    def test_reject_repeated_turn(self):
        self.report['cases'].append(self.row)
        with self.assertRaisesRegex(ValueError,'重复'):
            audit(self.report)
