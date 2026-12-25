"""Synthetic observations exercise legacy grading without publishing raw responses."""
import unittest

from research_v3.reattribution import reattribute_legacy, reattribution_markdown
from research_v3.text import ResearchError


class ReattributionTest(unittest.TestCase):
    def setUp(self):
        doc = dict(key="lab", title="样例", revision="v1", filename="lab.md",
                   text="培养箱温度为二十度，湿度为六成。")
        self.dataset = dict(schema=2, name="合成旧版计分", description="只用于回归测试",
                            documents=[doc], cases=[])
        self.report = dict(schema=1, cases=[])
        rubric = [dict(id=k, label=k, allOf=[[v]], evidenceAny=[v])
                  for k, v in (("temperature", "二十度"), ("humidity", "六成"))]
        temp = dict(text="二十度", citations=[dict(quote="温度为二十度")])
        humid = dict(text="六成", citations=[dict(quote="湿度为六成")])
        examples = [
            ("split", "answered", "answered", [temp, humid]),
            ("partial", "answered", "answered", [temp]),
            ("invalid", "answered", "rejected", []),
            ("empty", "abstain", "insufficient", []),
            ("extra", "abstain", "answered", [temp]),
        ]
        for key, expected, observed, claims in examples:
            positive = expected == "answered"
            self.dataset["cases"].append(dict(
                id=key, group="模拟数据", doc="lab", revision="v1", suite="standard",
                mode="summary", question="温湿度是多少？" if positive else "设备价格是多少？",
                expected=expected, rubric=rubric if positive else []))
            self.report["cases"].append(dict(
                id=key, expected=expected, observed=observed, claims=claims,
                rubricResults=[dict(id="joint", covered=False, grounded=False)] if positive else []))

    def test_legacy_outcomes_are_separated_without_inventing_decisions(self):
        result = reattribute_legacy(self.report, self.dataset)
        self.assertEqual({"answerTextRecorded": 3, "implicitEmptyClaims": 1,
                          "serverRejected": 1}, result["legacyOutcomeClasses"])
        self.assertEqual({"answered": {"answerTextRecorded": 2, "serverRejected": 1},
                          "abstain": {"answerTextRecorded": 1, "implicitEmptyClaims": 1}},
                         result["byExpected"])
        self.assertEqual(0, result["rules"]["explicitDecisionRecordedByLegacyReport"])
        self.assertFalse(result["rules"]["officialV2PassRateComputed"])
        self.assertTrue(all(row["legacyDecision"] == "未记录" for row in result["cases"]))
        rejected = next(r for r in result["cases"] if r["id"] == "invalid")
        self.assertEqual(0, rejected["legacyClaims"])
        self.assertTrue(rejected["atomicAuditOnly"])
        self.assertFalse(any(item.get("passed") for item in result["cases"]))

    def test_atomic_regrade_audits_old_rubric_failures(self):
        result = reattribute_legacy(self.report, self.dataset)
        self.assertEqual({"rows": 2, "atoms": 4, "covered": 3, "grounded": 3,
                          "fullyPassedRows": 1}, result["atomicRubricOnPositiveRecordedAnswerTexts"])
        self.assertEqual([{"id": "split", "oldFailedRubricIds": ["joint"]}],
                         result["legacyRubricFailuresRecoveredByAtomic"])
        unresolved = result["legacyRubricFailuresRemainingOnRecordedAnswerTexts"]
        self.assertEqual(["partial"], [row["id"] for row in unresolved])
        self.assertEqual(["humidity"], [a["id"] for a in unresolved[0]["atomicFailures"]])
        text = reattribution_markdown(result)
        self.assertIn("不替代真实重跑", text)
        self.assertIn("split", text)
        self.assertIn("不猜测新协议会通过", text)

    def test_rejects_wrong_report_or_dataset_schema(self):
        with self.assertRaisesRegex(ResearchError, "schema=1"):
            reattribute_legacy({"schema": 2, "cases": []}, self.dataset)
        with self.assertRaisesRegex(ResearchError, "schema=2"):
            reattribute_legacy(self.report, {**self.dataset, "schema": 1})
        with self.assertRaisesRegex(ResearchError, "不一致"):
            reattribute_legacy({**self.report, "cases": self.report["cases"][:-1]}, self.dataset)


if __name__ == "__main__":
    unittest.main()
