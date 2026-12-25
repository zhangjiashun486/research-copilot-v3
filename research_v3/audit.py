"""Offline audit of saved generation results. No model or API key required."""
import argparse
from collections import Counter
import json
from pathlib import Path


def classify(row):
    if row['passed'] is True:
        return '通过'
    if row.get('failureKind'):
        return {'protocol':'格式错误','evidence':'引文错误','upstream':'调用失败'}.get(
            row['failureKind'],'其他错误')
    if row['expected']=='abstain' and row['decision']=='answer':
        return '应拒答却作答'
    if row['expected']=='answered' and row['decision']=='abstain':
        return '应答却拒答'
    if any(not r['covered'] for r in row['rubricResults']):
        return '要点遗漏'
    if any(not r['grounded'] for r in row['rubricResults']):
        return '要点缺少依据'
    return '待人工复核'


def audit(report):
    rows = report['cases']
    if not rows or len({r['id'] for r in rows}) != len(rows):
        raise ValueError('报告为空或存在重复轮次')
    counts = Counter()
    failed = []
    for row in rows:
        if type(row['passed']) is not bool:
            raise ValueError('无效的通过标记')
        cause = classify(row)
        counts[cause] += 1
        if not row['passed']:
            failed.append({'id':row['id'],'group':row['group'],'reason':cause})
    abstain = [r for r in rows if r['expected']=='abstain']
    metrics = dict(cases=len(rows),strictPassed=counts['通过'],abstainCases=len(abstain),
                   abstainCorrect=sum(r['passed'] for r in abstain))
    if any(report['summary'].get(k)!=v for k,v in metrics.items()):
        raise ValueError('汇总与逐轮记录不一致')
    return dict(metrics,counts=dict(counts),failures=failed)


def main():
    parser = argparse.ArgumentParser(description='离线核对计分轮次、拒答及失败分类')
    parser.add_argument('report',type=Path)
    args=parser.parse_args()
    result = audit(json.loads(args.report.read_text(encoding='utf-8-sig')))
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=='__main__':
    main()
