"""Supervised text routing with character TF-IDF and distance-weighted kNN."""

import re
from collections import Counter
from functools import lru_cache
from math import log, sqrt
from pathlib import Path

from .engine import GUIDE

DATA = Path(__file__).parent / "data"
CUTOFF = 0.18
MARGIN = 0.035
K = 3
GENERIC = {
    "设备",
    "终端",
    "平台",
    "怎么",
    "么查",
    "如何",
    "后台",
    "日志",
    "出现",
    "机器",
    "更新",
    "升级",
    "固件",
    "一直",
    "一个",
    "为什么",
}
KEYWORDS = {
    "ack": ("确认", "回执", "ack"),
    "download": ("下载", "超时", "重试"),
    "rollback": ("回滚", "回退"),
    "version": ("版本号", "不一致"),
    "verify": ("校验", "验包"),
    "conflict": ("冲突", "矛盾", "序号"),
}


def dataset(name):
    return [
        tuple(row.split("\t"))
        for row in (DATA / f"{name}.tsv").read_text(encoding="utf8").splitlines()
        if row.strip()
    ]


def features(text):
    grams = Counter()
    for token in re.findall(r"[a-z_]+|[\u3400-\u9fff]+", text.lower()):
        for size in (1, 2):
            if token.isascii():
                grams[token] += 1
                break
            for i in range(len(token) - size + 1):
                grams[token[i : i + size]] += 0.75 if size == 1 else 1
    return grams


class Router:
    def __init__(self, examples):
        df = Counter(f for _, text in examples for f in features(text))
        self.idf = {f: 1 + log((len(examples) + 1) / (n + 1)) for f, n in df.items()}
        self.unseen = 2.0
        self.docs = [(label, text, self.vector(text)) for label, text in examples]

    def vector(self, text):
        # Unseen grams count in the norm so partial matches on rare questions stay weak.
        raw = {f: tf * self.idf.get(f, self.unseen) for f, tf in features(text).items()}
        norm = sqrt(sum(x * x for x in raw.values())) or 1
        return {f: w / norm for f, w in raw.items()}

    def predict(self, text):
        query = self.vector(text)
        hits = sorted(
            (
                (sum(w * doc.get(f, 0) for f, w in query.items()), label, example)
                for label, example, doc in self.docs
            ),
            reverse=True,
        )[:K]
        votes = Counter()
        for similarity, label, _ in hits:
            votes[label] += similarity**2
        ranking = votes.most_common()
        winner, score = ranking[0]
        gap = sqrt(score) - (sqrt(ranking[1][1]) if len(ranking) > 1 else 0)
        best, _, match = next(item for item in hits if item[1] == winner)
        overlap = any(
            len(f) > 1 and f not in GENERIC and f in query for f in features(match)
        )
        guess = winner if overlap and best >= CUTOFF and gap >= MARGIN else "unknown"
        return {
            "label": guess,
            "match": match if best > 0 else "",
            "similarity": round(best, 3),
            "name": GUIDE[guess][1] if guess != "unknown" else "证据不足，暂不分类",
        }


@lru_cache(maxsize=1)
def router():
    return Router(dataset("train"))


def route(session, question):
    if not isinstance(question, str) or not 1 <= len(question.strip()) <= 240:
        raise ValueError("请输入 1 至 240 个字符")
    result = router().predict(question)
    if result["label"] == "unknown":
        guard = "abstain"
    elif result["label"] != session["code"]:
        guard = "mismatch"
    else:
        guard = "aligned"
    return dict(
        **result, guard=guard, observed=session["title"], check=session["check"]
    )


def baseline(text):
    return next(
        (
            label
            for label, words in KEYWORDS.items()
            if any(word in text.lower() for word in words)
        ),
        "unknown",
    )


def evaluate(split="test"):
    tests = dataset(split)
    rows = [
        {
            "text": text,
            "actual": truth,
            "predicted": router().predict(text)["label"],
            "baseline": baseline(text),
        }
        for truth, text in tests
    ]
    known = [row for row in rows if row["actual"] != "unknown"]
    other = [row for row in rows if row["actual"] == "unknown"]
    return {
        "train": len(router().docs),
        "size": len(rows),
        "rows": rows,
        "correct": sum(r["actual"] == r["predicted"] for r in rows),
        "baseline": sum(r["actual"] == r["baseline"] for r in rows),
        "rejected": sum(r["predicted"] == "unknown" for r in other),
        "other": len(other),
        "covered": sum(r["predicted"] != "unknown" for r in known),
        "known": len(known),
        "labels": {**{k: GUIDE[k][1] for k in KEYWORDS}, "unknown": "拒答"},
    }
