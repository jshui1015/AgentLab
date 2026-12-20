"""Offline cross-language retrieval probes. Run from the repository root."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from src.memory import MemoryStore

PROBES = [
    ("Check remaining seats before admitting additional participants.", "名额用完之后如何处理新学员？"),
    ("Keep purchase receipts for expense reimbursement.", "报销差旅费所需的凭据"),
    ("Lend cameras for seven days and track overdue returns.", "器材出借超过一星期未归还"),
    ("Compare greenhouse gas emissions of disposable and reusable cups.", "对比不同饮料容器的碳排放"),
    ("Wheelchair access depends on lifts and step-free entrances.", "轮椅用户怎样进入教学楼上层？"),
    ("Forecast pension withdrawals over the next decade.", "未来十年的退休金领取计划"),
    ("Assign dormitory beds to incoming freshmen.", "新生宿舍如何分配床位"),
    ("Medicine costs depend on health insurance coverage.", "医疗保险可以支付哪些药费"),
    ("Restore the previous release when deployment fails.", "发布失败后回退至上个版本"),
    ("Resolve competing lost property claims through the organizer.", "两人争领同一件遗失物品"),
]
HOLDOUT = [
    ("Return overdue books to the library circulation desk.", "图书借阅超期后在哪里归还"),
    ("Record student attendance with a sign-in sheet.", "课堂出勤情况如何登记"),
    ("Renew expired passports before travelling abroad.", "出国前更新过期护照"),
    ("Separate recyclable packaging from food waste.", "厨余垃圾和可回收物如何分类"),
    ("Issue refunds for cancelled concert tickets.", "音乐会取消以后退票款"),
    ("Assign shared laboratory equipment to researchers by time slot.", "实验仪器按时段分配给研究人员"),
    ("Extend assignment deadlines for sick students.", "学生因病延期提交作业"),
    ("Report a broken air conditioner to campus maintenance.", "向学校报修空调故障"),
    ("Compare electricity usage across academic buildings.", "各教学楼用电量对比"),
    ("Arrange a shuttle bus between the station and campus.", "地铁站到大学的接驳巴士"),
]


def probe(cases):
    with TemporaryDirectory() as tmp:
        store = MemoryStore(Path(tmp) / "probe.sqlite")
        for i, (text, _) in enumerate(cases):
            store.record_experience(
                "writer",
                dict(
                    task_id=str(i),
                    subtask_id="draft",
                    role="coder",
                    attempt=1,
                    outcome="SUCCEEDED",
                    validation_scope="final",
                    summary=text,
                ),
            )

        def run(query):
            hits = store.retrieve_memory("writer", "coder", query)
            return [int(h["source_task_id"]) for h in hits]

        start = perf_counter()
        cross = [run(q) for _, q in cases]
        took = perf_counter() - start
        exact = [run(q) for q, _ in cases]
        return dict(
            cross=cross,
            top1=sum(ids[:1] == [i] for i, ids in enumerate(cross)),
            top3=sum(i in ids for i, ids in enumerate(cross)),
            exact_top1=sum(ids[:1] == [i] for i, ids in enumerate(exact)),
            unrelated=[run(q) for q in ("如何烘焙巧克力蛋糕", "火星的公转周期是多少", "古典钢琴曲的曲谱")],
            cross_seconds=round(took, 3),
        )


if __name__ == "__main__":
    print(json.dumps({"development": probe(PROBES), "holdout": probe(HOLDOUT)}, indent=2))
