"""Audit and visualize a completed real paired benchmark; never calls an API."""
import argparse
import csv
import hashlib
import json
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.evaluation.memory_ab_runner import PENDING, summarize
from src.evaluation.memory_benchmark import FAMILIES, grade, load_dataset

LABELS = {"word_frequency": "Word frequency", "sentiment": "Rule sentiment",
          "deduplication": "Deduplication", "retrieval": "Lexical retrieval"}
CHINESE = dict(zip(FAMILIES, ("词频统计", "规则情感", "文本去重", "词项检索")))
COLORS = {"off": "#627089", "on": "#197F78"}


def save_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def audit_drafts(row, gold):
    """Secondary diagnostic: any produced draft; never replaces published scoring."""
    if not row.get("run_id"):
        return {"drafts": [], "any_correct_draft": False, "budget_exhausted": False, "feedback": []}
    workspace = (ROOT / "runs" / row["run_id"]).resolve()
    if not (workspace / "graph.json").is_file():
        return {"drafts": [], "any_correct_draft": False, "budget_exhausted": False,
                "feedback": ["No completed Graph report was available for this setup failure."]}
    graph = json.loads((workspace / "graph.json").read_text())
    bodies = list(graph.get("results", {}).values()) + [r.get("result") for r in graph.get("invalidated_results", [])]
    feedback = [graph["error"]] if graph.get("error") else []
    for body in filter(None, bodies):
        for value in (body.get("feedback"), body.get("execution", {}).get("error"),
                      (body.get("local_verification") or {}).get("feedback")):
            if value:
                feedback.append(value)
    drafts = []
    for path in sorted(workspace.glob("workspaces/**/coder/work/result.txt")):
        if not path.resolve().is_relative_to(workspace):
            raise ValueError("Draft path escaped its run workspace")
        text = path.read_text(encoding="utf-8")
        drafts.append({"path_within_run": path.relative_to(workspace).as_posix(),
                       "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                       "grade": grade(text, gold), "artifact": text})
    return {"drafts": drafts, "any_correct_draft": any(d["grade"]["exact_match"] for d in drafts),
            "budget_exhausted": any("预算已用完" in f for f in feedback), "feedback": feedback}


def load_and_check(experiment):
    config = json.loads((experiment / "config.json").read_text())
    rows = json.loads((experiment / "records.json").read_text())
    if len(rows) != config["planned_runs"]:
        raise ValueError(f"Experiment incomplete: {len(rows)}/{config['planned_runs']}; no final report generated")
    assert len({(r["case_id"], r["repeat"], r["mode"]) for r in rows}) == len(rows)
    assert {(r["case_id"], r["repeat"], r["mode"]) for r in rows} == {
        (r["case_id"], r["repeat"], r["mode"]) for r in config["schedule"]}
    dataset=ROOT / "benchmarks/memory_ab/v1"
    for name,digest in config['dataset_manifest']['sha256'].items():
        assert hashlib.sha256((dataset/name).read_bytes()).hexdigest()==digest
    _, gold = load_dataset(dataset)
    for row in rows:
        assert row["initial_snapshot_sha256"] == config["initial_snapshot_sha256"]
        assert row["http_calls"] == len(row["request_budget"]["calls"]) <= config["request_limit_per_run"]
        assert grade(row["artifact"], gold[row["case_id"]]) == row["grade"]
    summary = summarize(rows)
    assert summary == json.loads((experiment / "summary.json").read_text())
    assert sum(r["http_calls"] for r in rows) <= config["maximum_http_calls"]
    return config, rows, gold, summary


def plot(rows, summary, config, directory):
    os.environ.setdefault("MPLCONFIGDIR", str(ROOT / "runs/report-cache/matplotlib"))
    cache=ROOT / "runs/report-cache"
    cache.mkdir(parents=True,exist_ok=True)
    os.environ.setdefault("XDG_CACHE_HOME",str(cache))
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    from matplotlib.colors import ListedColormap
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 11,
                         "axes.spines.top": False, "axes.spines.right": False,
                         "svg.fonttype": "none", "savefig.facecolor": "white"})
    fig, axes = plt.subplots(2, 2, figsize=(13.5, 9), layout="constrained")
    fig.suptitle(f"Memory on vs off | {len(config['case_ids'])} cases, {config['repeats']} paired trial(s) per case", fontsize=17, fontweight="bold")
    arms = summary["arms"]
    def grouped(ax, labels, off, on, ylabel, ceiling=None):
        x = np.arange(len(labels))
        for mode, values, shift in (("off", off, -.19), ("on", on, .19)):
            bars = ax.bar(x + shift, values, .36, color=COLORS[mode], label="No memory" if mode=="off" else "Memory on", zorder=3)
            ax.bar_label(bars, labels=[str(v) if isinstance(v,int) else f"{v:.1f}" for v in values], padding=4, fontsize=10)
        ax.set_xticks(x, labels)
        ax.set_ylabel(ylabel)
        ax.set_ylim(0, ceiling or max(off + on + [1]) * 1.18)
        ax.grid(axis="y", alpha=.2, zorder=0)
    metrics = ("objective_exact_rate", "mean_field_score", "graph_success_rate")
    grouped(axes[0,0], ["Exact published answer", "Mean field score", "Graph accepted"],
            [100 * (arms['off'][m] or 0) for m in metrics], [100 * (arms['on'][m] or 0) for m in metrics], "Percent (%)", 110)
    axes[0,0].set_title("Quality: independent answer key vs model acceptance")
    axes[0,0].legend(frameon=False, loc="upper left")
    grouped(axes[0,1], [LABELS[f].replace(' ', '\n', 1) for f in FAMILIES],
            [100*(summary['by_family'][f]['off']['objective_exact_rate'] or 0) for f in FAMILIES],
            [100*(summary['by_family'][f]['on']['objective_exact_rate'] or 0) for f in FAMILIES], "Exact match (%)", 110)
    axes[0,1].set_title("By task family (exact match on published answers)")
    modes = ("off", "on")
    ax = axes[1,0]
    times = [[r["active_seconds"] for r in rows if r["mode"]==m and r['status'] not in PENDING] for m in modes]
    means = [sum(v)/len(v) if v else 0 for v in times]
    bars = ax.bar([0,1], means, color=[COLORS[m] for m in modes], width=.5, alpha=.35)
    for i, values in enumerate(times):
        jitter = np.linspace(-.12,.12,len(values))
        ax.scatter(i+jitter, values, color=COLORS[modes[i]], s=18, zorder=4)
    ax.set_xticks([0,1], [f"No memory\nmean {means[0]:.2f}s", f"Memory on\nmean {means[1]:.2f}s"])
    ax.set_ylim(0,max([1]+[v for values in times for v in values])*1.18)
    ax.set_ylabel("Active seconds per run")
    ax.set_title("Time: bars = means; dots = individual runs")
    ax.grid(axis="y", alpha=.2)
    grouped(axes[1,1], ["HTTP calls (total)"], [arms['off']['http_calls']], [arms['on']['http_calls']], "Requests")
    axes[1,1].set_title("Actual usage, including retries and failed requests")
    fig.supxlabel("deepseek-flash · same inputs / seed bank / budget · descriptive results, not a significance test", fontsize=10)
    for extension in ('png','svg'):
        fig.savefig(directory/f'overview.{extension}', dpi=180)
    plt.close(fig)
    case_ids = [identity for family in FAMILIES for identity in sorted(config['case_ids']) if identity.startswith('test-'+family+'-')]
    matrix = []
    for identity in case_ids:
        values = [[float(r['grade']['exact_match']) for r in rows
                   if r['case_id']==identity and r['mode']==m and r['status'] not in PENDING] for m in modes]
        matrix.append([sum(v)/len(v) if v else float('nan') for v in values])
    fig, ax = plt.subplots(figsize=(7.5, 10), layout='constrained')
    colors = ListedColormap(['#E9D5C4','#197F78']);colors.set_bad('#DDE2E9')
    ax.imshow(matrix, cmap=colors, vmin=0, vmax=1, aspect='auto')
    for y, pair in enumerate(matrix):
        for x, value in enumerate(pair):
            ax.text(x, y, 'pending' if np.isnan(value) else f'{value:.0%}', ha='center', va='center',
                    color='white' if value==1 else '#26384A', fontsize=11)
    ax.set_xticks([0,1],['No memory','Memory on'])
    ax.set_yticks(range(len(case_ids)),[i.removeprefix('test-') for i in case_ids])
    ax.set_title(f"Published answer: exact-match rate by case\n{config['repeats']} paired trial(s) per case", pad=15)
    ax.tick_params(length=0)
    for spine in ax.spines.values():spine.set_visible(False)
    for extension in ('png','svg'):fig.savefig(directory/f'case-matrix.{extension}',dpi=180)
    plt.close(fig)


def compute_outcome_counts(rows, audits):
    names = ("Correct\npublished", "Accepted\nwrong answer", "Budget\nexhausted", "Other\nGraph failure", "Pending /\nunknown")
    counts = {m: [0] * len(names) for m in ('off', 'on')}
    for row, audit in zip(rows, audits):
        if row['status'] in PENDING:
            category = 4
        elif row['status'] == 'SUCCEEDED':
            category = 0 if row['grade']['exact_match'] else 1
        else:
            category = 2 if audit['budget_exhausted'] else 3
        counts[row['mode']][category] += 1
    assert all(sum(counts[m]) == sum(r['mode'] == m for r in rows) for m in counts)
    return names, counts


def plot_failures(rows, audits, directory):
    names, counts = compute_outcome_counts(rows, audits)
    import matplotlib.pyplot as plt
    import numpy as np
    fig,ax=plt.subplots(figsize=(11,4.5),layout='constrained')
    for mode,shift in (('off',-.19),('on',.19)):
        bars=ax.bar(np.arange(len(names))+shift,counts[mode],.36,color=COLORS[mode],label='No memory' if mode=='off' else 'Memory on')
        ax.bar_label(bars,padding=4)
    ax.set_xticks(range(len(names)),names)
    ax.set_ylabel('Runs (count)')
    ax.set_ylim(0,max(counts['off']+counts['on']+[1])*1.2)
    ax.set_title('Outcome distribution | every run retained; budget is a proximate failure cause')
    ax.legend(frameon=False)
    ax.grid(axis='y',alpha=.2)
    for ext in ('png','svg'):fig.savefig(directory/f'outcomes.{ext}',dpi=180)
    plt.close(fig)
    return counts


def report(experiment, output):
    config, rows, gold, summary = load_and_check(experiment)
    output.mkdir(parents=True, exist_ok=True)
    for filename in ('config.json','records.json','summary.json','results.csv'):
        shutil.copyfile(experiment/filename, output/filename)
    audits = [{"case_id":r['case_id'],"mode":r['mode'],"run_id":r['run_id'],
               **audit_drafts(r,gold[r['case_id']])} for r in rows]
    save_json(output/'draft-audit.json', audits)
    try:
        plot(rows, summary, config, output)
        outcome_counts = plot_failures(rows, audits, output)
    except ModuleNotFoundError:
        _, outcome_counts = compute_outcome_counts(rows, audits)
    save_json(output/'outcome-counts.json',outcome_counts)
    pairs={}
    for row in rows:pairs.setdefault((row['case_id'],row['repeat']),{})[row['mode']]=row
    paired_rows=[]
    for (case_id,repeat),pair in sorted(pairs.items()):
        left,right=pair['off'],pair['on']
        complete=left['status'] not in PENDING and right['status'] not in PENDING
        paired_rows.append({'case_id':case_id,'family':left['family'],'repeat':repeat,
            'off_status':left['status'],'on_status':right['status'],
            'off_exact':left['grade']['exact_match'],'on_exact':right['grade']['exact_match'],
            'on_minus_off_exact':int(right['grade']['exact_match'])-int(left['grade']['exact_match']) if complete else None,
            'off_field_score':left['grade']['field_score'],'on_field_score':right['grade']['field_score'],
            'off_seconds':left['active_seconds'],'on_seconds':right['active_seconds'],
            'off_http_calls':left['http_calls'],'on_http_calls':right['http_calls'],
            'off_run_id':left['run_id'],'on_run_id':right['run_id']})
    with (output/'paired-results.csv').open('w',newline='',encoding='utf-8') as stream:
        writer=csv.DictWriter(stream,fieldnames=list(paired_rows[0]));writer.writeheader();writer.writerows(paired_rows)
    def pct(n):return '—' if n is None else f'{100*n:.2f}%'
    def dec(n):return '—' if n is None else f'{n:.2f}'
    arms=summary['arms'];paired=summary['paired']
    off,on=arms['off'],arms['on']
    lines=['# DeepSeek 记忆开关真实对照结果','',
        f"日期：2026-11-18（香港）。{len(config['case_ids'])} 题各 {config['repeats']} 次、共 {config['planned_runs']} 个运行，属于初步描述性实验，不是课程 HKGAI 正式成绩。", '',
        '![对照总览](overview.png)', '',
        '| 指标 | 无记忆 off | 有记忆 on |','| --- | ---: | ---: |']
    for label,key,formatter in [('客观完全正确率（正式发布产物）','objective_exact_rate',pct),
        ('平均字段正确率','mean_field_score',pct),('Graph 成功率（模型验收）','graph_success_rate',pct),
        ('模型错误放行次数','false_accepts',str),('平均返工次数','mean_revisions',dec),
        ('平均活跃耗时（秒）','mean_active_seconds',dec),('正确结果平均耗时（秒）','mean_correct_active_seconds',dec),
        ('实际 HTTP 请求','http_calls',str),('输入 token（服务报告）','prompt_tokens',str),
        ('输出 token（服务报告）','completion_tokens',str),('等待或 UNKNOWN','pending',str),
        ('经验命中条数（各检索阶段累计）','memory_hits',str),
        ('同家族训练来源命中条数','relevant_memory_hits',str),
        ('记忆隔离／后端异常运行数','invalid_memory_contract_runs',str)]:
        lines.append(f'| {label} | {formatter(off[key])} | {formatter(on[key])} |')
    delta=paired['exact_rate_delta_percentage_points']
    delta_text='暂无完整配对' if delta is None else f'{delta:+.2f} 个百分点'
    lines += ['',f"完整配对 {paired['complete_pairs']} 对；on 赢 {paired['on_wins']}、off 赢 {paired['off_wins']}、平局 {paired['ties']}。"
              f"完全正确率 on−off = {delta_text}。", '',
              '“同家族”按训练来源的 family 标签计算，仅用于检查检索是否偏离任务类型；跨家族经验也可能有帮助，不能把这个数字直接当成语义检索准确率或因果使用证据。', '',
              '## 分家族结果', '', '| 家族 | off 完全正确 | on 完全正确 |','| --- | ---: | ---: |']
    for f in FAMILIES:
        lines.append(f"| {CHINESE[f]} | {pct(summary['by_family'][f]['off']['objective_exact_rate'])} | {pct(summary['by_family'][f]['on']['objective_exact_rate'])} |")
    audit_index={(a['case_id'],a['mode']):a for a in audits}
    wins=[p for p in paired_rows if p['on_minus_off_exact']==1]
    lines += ['', '## 配对差值的具体来源', '']
    for pair in wins:
        draft=audit_index[(pair['case_id'],'off')]['any_correct_draft']
        lines.append(f"- `{pair['case_id']}`：off 状态 `{pair['off_status']}`，on 状态 `{pair['on_status']}`；"
                     f"off 曾生成正确草稿：`{draft}`。")
    lines += ['', '若失败组已有正确草稿而未通过交付，差值体现的是正式交付过程，不能解读成失败组不会计算这道题。模型验收有随机性，本轮没有证明差异由记忆因果造成。']
    lines += ['', '## 正式交付与草稿审计', '',
        '主要评分口径保持运行前定义：只评分 Graph 正式发布到运行根目录的 result.txt。失败且未发布的运行按失败保留，不能用未验收草稿替换正式结果。', '',
        '以下仅用于定位流程问题：宿主检查 coder 工作区里曾生成过的各份 result.txt，只要任一份与答案键完全一致，记为“存在过正确草稿”。它允许查看历史返工版本，不是最终质量指标，也不能用来宣称记忆改善；完整路径、文件哈希、内容和验收反馈见 draft-audit.json。', '',
        '| 审计项 | off | on |','| --- | ---: | ---: |']
    for label,predicate in [('存在过正确草稿',lambda a:a['any_correct_draft']),
                            ('错误链明确提到请求预算耗尽',lambda a:a['budget_exhausted'])]:
        lines.append(f"| {label} | {sum(predicate(a) for a in audits if a['mode']=='off')} | {sum(predicate(a) for a in audits if a['mode']=='on')} |")
    lines += ['', '![结果与失败分布](outcomes.png)', '',
        '预算耗尽是错误链明确记录的直接停止原因，早先的模型验收拒绝、输出错误等仍可能是根因；完整反馈保留，不仅凭请求数推断失败原因。', '',
        '![逐题完全正确矩阵](case-matrix.png)', '', '## 配置与边界', '',
        f"- 冻结代码：`{config['code_commit']}`；启动时工作区有未提交变更：`{config['code_dirty']}`。",
        f"- 模型 `{config['model']}`，温度 {config['temperature']}，每运行 {config['request_limit_per_run']} 次 HTTP／每次 {config['output_tokens_per_call']} 输出 token 上限，返工上限 {config['max_revisions']}、单线程。",
        f"- 共调用 {sum(r['http_calls'] for r in rows)} 次 HTTP，请求上限 {config['maximum_http_calls']}。失败及重试均保留，没有重跑到通过。",
        f"- 数据 memory-ab-v1；初始经验快照 SHA-256 `{config['initial_snapshot_sha256']}`。每个 case/mode/repeat 使用独立副本，所有记录的初始哈希均一致。",
        '- 两组具有相同的完整规则。记忆是 8 条人工整理的训练经验，不是自动学习的实证；测试答案键只由宿主评分器读取。',
        '- 这次只有每题一次；24 题是公开合成诊断任务，不是独立重复的大样本。观察到差值也不能作显著性或因果结论。',
        '- 失败可能来自规划、模型验收、工具交付、请求预算或答案错误。更快的失败不表示效率提高；同时查看正确结果耗时、草稿审计及失败反馈。',
        '- 该实验只测冻结训练经验的迁移，不测持续进化、真实HKGAI成绩或未见课程数据的泛化。', '',
        '## 可复核文件', '',
        '[逐次 CSV](results.csv) · [逐题配对 CSV](paired-results.csv) · [原始运行记录](records.json) · [汇总 JSON](summary.json) · [配置](config.json) · [草稿审计](draft-audit.json)', '']
    (output/'README.md').write_text('\n'.join(lines),encoding='utf-8')
    hashes={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in output.iterdir() if p.is_file() and p.name!='evidence-manifest.json'}
    save_json(output/'evidence-manifest.json', {'origin_experiment':experiment.name,'real_model_calls':sum(r['http_calls'] for r in rows),
        'planned_runs':config['planned_runs'],'completed_records':len(rows),'independent_grades_rechecked':True,
        'summary_recomputed_and_matched':True,'sha256':hashes})
    print(json.dumps({'output':str(output),'arms':arms,'paired':paired},ensure_ascii=False))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('experiment',type=Path)
    parser.add_argument('output',type=Path)
    args=parser.parse_args()
    report(args.experiment.resolve(),args.output.resolve())
