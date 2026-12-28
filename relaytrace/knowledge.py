"""Local page-aware RAG. Search text is data, never an executable instruction."""

import os
import re
from collections import Counter
from contextlib import closing
from functools import lru_cache
from hashlib import sha256
from io import BytesIO
from math import log
from pathlib import Path
from threading import Lock

import numpy as np

from .assistant import BOOKS

MAX_UPLOAD = 4 * 1024 * 1024
DIM = 512
MODEL_SHA = "15b717c382bcb518ba457b93ea6850ede7f4f1cd8937454aa06972366cd19bcc"
TOKEN_SHA = "48cea5d44424912a6fd1ea647bf4fe50b55ab8b1e5879c3275f80e339e8fae26"
MODEL_LOCK = Lock()


def tokens(text):
    words = re.findall(r"[a-z0-9_]+|[\u3400-\u9fff]+", text.lower())
    return [
        t
        for w in words
        for t in (
            [w]
            if w.isascii() or len(w) == 1
            else [w[i : i + 2] for i in range(len(w) - 1)]
        )
    ]


class Encoder:
    def __init__(self, path):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        model, tok = path / "model_quantized.onnx", path / "tokenizer.json"
        for file, expected in ((model, MODEL_SHA), (tok, TOKEN_SHA)):
            if sha256(file.read_bytes()).hexdigest() != expected:
                raise ValueError("BGE 文件与版本不符，请核验模型")
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 3
        self.session = ort.InferenceSession(
            str(model), sess_options=opts, providers=["CPUExecutionProvider"]
        )
        self.tok = Tokenizer.from_file(str(tok))
        self.tok.enable_truncation(max_length=384)
        self.tok.enable_padding()

    def encode(self, texts):
        parts = []
        for start in range(0, len(texts), 8):
            encoded = self.tok.encode_batch(texts[start : start + 8])
            inputs = {
                k: np.array([getattr(e, v) for e in encoded], dtype=np.int64)
                for k, v in (
                    ("input_ids", "ids"),
                    ("attention_mask", "attention_mask"),
                    ("token_type_ids", "type_ids"),
                )
            }
            vectors = self.session.run(None, inputs)[0][:, 0, :]
            parts.append(
                vectors
                / np.maximum(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-9)
            )
        return np.vstack(parts).astype("<f4")


@lru_cache(maxsize=1)
def _encoder(root):
    return Encoder(Path(root))


def encoder():
    root = os.getenv("RELAY_BGE")
    if not root:
        return None
    with MODEL_LOCK:
        return _encoder(root)


def chunks(filename, data):
    if not data or len(data) > MAX_UPLOAD:
        raise ValueError("文档为空或超过 4 MiB")
    ext = Path(filename).suffix.lower()
    if ext == ".pdf":
        from pypdf import PdfReader

        try:
            reader = PdfReader(BytesIO(data))
            if reader.is_encrypted or len(reader.pages) > 60:
                raise ValueError
            pages = [page.extract_text() or "" for page in reader.pages]
        except Exception as exc:
            raise ValueError("请使用未加密、可提取文字且不超过 60 页的 PDF") from exc
    elif ext in (".txt", ".md"):
        try:
            pages = [data.decode("utf-8-sig")]
        except UnicodeError as exc:
            raise ValueError("请将文本保存为 UTF-8") from exc
    else:
        raise ValueError("支持 PDF、TXT、Markdown")
    result = []
    for number, text in enumerate(pages, 1):
        text = " ".join(text.replace("\x00", " ").split())
        for start in range(0, len(text), 260):
            result.append((number, text[start : start + 300]))
            if len(result) > 150:
                raise ValueError("单份文档最多 150 个分段，请拆分文件")
            if start + 300 >= len(text):
                break
    if not result:
        raise ValueError("未提取到文本。扫描版请先做 OCR")
    return result


def bm25(query, segments):
    words = set(tokens(query))
    docs = [Counter(tokens(t)) for t in segments]
    df = Counter(k for d in docs for k in d)
    avg = sum(sum(d.values()) for d in docs) / max(len(docs), 1) or 1
    scores = []
    for doc in docs:
        norm = 1.2 * (0.25 + 0.75 * sum(doc.values()) / avg)
        scores.append(
            sum(
                log(1 + (len(docs) - df[w] + 0.5) / (df[w] + 0.5))
                * 2.2
                * doc[w]
                / (doc[w] + norm)
                for w in sorted(words)
                if doc[w]
            )
        )
    return np.array(scores)


@lru_cache(maxsize=8)
def builtin_vector(root, text):
    return _encoder(root).encode([text])[0].tobytes()


class Library:
    def __init__(self, archive):
        self.archive = archive
        with closing(archive.connect()) as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS library (
             id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
             digest TEXT UNIQUE, added TEXT DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE IF NOT EXISTS paragraphs (
             doc INTEGER, idx INTEGER, page INTEGER, body TEXT, vector BLOB,
             PRIMARY KEY (doc,idx));
            """)

    def list(self):
        with closing(self.archive.connect()) as db:
            return [
                dict(r)
                for r in db.execute("""SELECT d.id,d.title,d.added,count(*) AS chunks,
                     count(v.vector) AS indexed FROM library d JOIN paragraphs v ON d.id=v.doc
                     GROUP BY d.id ORDER BY d.id DESC""")
            ]

    def add(self, title, data):
        if not re.fullmatch(r"[\w .()\-\u3400-\u9fff]{1,100}", title):
            raise ValueError("请简化文件名，使用中英文、数字、括号、点或短横线")
        digest = sha256(data).hexdigest()
        pieces = chunks(title, data)
        emb = encoder()
        vectors = emb.encode([p[1] for p in pieces]) if emb else None
        with closing(self.archive.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM library WHERE digest=?", (digest,)).fetchone():
                raise ValueError("相同内容已存在")
            if (
                db.execute("SELECT count(*) FROM paragraphs").fetchone()[0]
                + len(pieces)
                > 2000
            ):
                raise ValueError("最多保存 2000 个片段")
            key = db.execute(
                "INSERT INTO library(title,digest) VALUES (?,?)", (title, digest)
            ).lastrowid
            db.executemany(
                "INSERT INTO paragraphs VALUES (?,?,?,?,?)",
                [
                    (key, i, page, body, vectors[i].tobytes() if emb else None)
                    for i, (page, body) in enumerate(pieces)
                ],
            )
        return {"id": key, "chunks": len(pieces)}

    def remove(self, key):
        with closing(self.archive.connect()) as db, db:
            db.execute("DELETE FROM paragraphs WHERE doc=?", (key,))
            if not db.execute("DELETE FROM library WHERE id=?", (key,)).rowcount:
                raise ValueError("文档已不存在")
        return {"deleted": key}

    def search(self, query, limit=4, include_books=True):
        if (
            not isinstance(query, str)
            or not 1 <= len(query.strip()) <= 240
            or not 1 <= limit <= 10
        ):
            raise ValueError("请输入 1–240 个字符")
        docs = []
        if include_books:
            docs = [
                {
                    "title": b["title"],
                    "ref": b["id"],
                    "page": 1,
                    "body": b["text"] + " " + " ".join(b["checks"]),
                    "vector": None,
                }
                for b in BOOKS
            ]
        with closing(self.archive.connect()) as db:
            docs.extend(
                dict(r)
                for r in db.execute("""SELECT title, 'D'||doc||'.'||(idx+1) AS ref,
                         page, body, vector FROM paragraphs JOIN library ON id=doc ORDER BY doc,idx""")
            )
        if not docs:
            return []
        lexical = bm25(query, [d["title"] + " " + d["body"] for d in docs])
        emb = encoder()
        semantic = np.zeros(len(docs))
        if emb:
            for d in docs:
                if d["ref"].startswith("KB-"):
                    d["vector"] = builtin_vector(os.environ["RELAY_BGE"], d["body"])
            missing = [i for i, d in enumerate(docs) if d["vector"] is None]
            if missing:
                vectors = emb.encode([docs[i]["body"] for i in missing])
                for i, v in zip(missing, vectors):
                    docs[i]["vector"] = v.tobytes()
                with closing(self.archive.connect()) as db, db:
                    for i in missing:
                        ref = docs[i]["ref"]
                        if ref.startswith("D"):
                            key, n = map(int, ref[1:].split("."))
                            db.execute(
                                "UPDATE paragraphs SET vector=? WHERE doc=? AND idx=?",
                                (docs[i]["vector"], key, n - 1),
                            )
            matrix = np.stack(
                [np.frombuffer(d["vector"], dtype="<f4", count=DIM) for d in docs]
            )
            semantic = (
                matrix
                @ emb.encode(["为这个句子生成表示以用于检索相关文章：" + query])[0]
            )
        # Keep lexical hits for uncommon event identifiers even when cosine similarity is low.
        rank = 0.45 * lexical / max(lexical.max(), 0.00001) + 0.55 * semantic
        hits = []
        for i in np.argsort(-rank, kind="stable"):
            if lexical[i] <= 0 and semantic[i] < 0.52:
                continue
            d = docs[i]
            hits.append(
                {
                    "ref": d["ref"],
                    "title": d["title"],
                    "page": d["page"],
                    "body": d["body"],
                    "bm25": round(float(lexical[i]), 3),
                    "cosine": round(float(semantic[i]), 3) if emb else None,
                }
            )
            if len(hits) >= limit:
                break
        return hits
