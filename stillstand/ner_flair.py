"""Names in the protocols with our own tagger (Flair, language model `multi` of ssrq_print#155), on a machine with a GPU.

    python ner_flair.py <best-model.pt> docs.jsonl flair.jsonl

Classes PER, LOC, ORG, as in the training data (Sammlung Schweizerischer Rechtsquellen). «jan[uarii]» is shown to the tagger as one
word without the brackets, «<» and «>» not at all. Windows of 60 words with 15 words of context on either side.
Output per paragraph with a name: {"id": "<doc>", "p": paragraph, "names": [{"t", "a", "b", "s": score}]}.
"""
import json
import re
import sys

W = re.compile(r"\[?\w+(?:[\[\]]+\w+)*\]?|[^\w\s<>\[\]]")
STEP, CONTEXT = 60, 15


def words(text: str) -> list[tuple[str, int, int]]:
    out = []
    for m in W.finditer(text):
        a, b, w = m.start(), m.end(), m.group()
        if w.startswith("[") and "]" not in w:                    # «[Hans Meyer]»: the bracket is not part of the word
            a, w = a + 1, w[1:]
        if w.endswith("]") and "[" not in w:
            b, w = b - 1, w[:-1]
        out.append((re.sub(r"[\[\]]", "", w), a, b))
    return out


def windows(toks: list) -> list[tuple[int, int, list]]:
    return [(a, max(0, a - CONTEXT), toks[max(0, a - CONTEXT):a + STEP + CONTEXT]) for a in range(0, len(toks), STEP)]


def main() -> None:
    import torch
    import flair
    from flair.data import Sentence
    from flair.models import SequenceTagger
    flair.device = torch.device("cuda:0" if torch.cuda.is_available() else "cpu")
    model, src, dst = sys.argv[1:4]
    tagger = SequenceTagger.load(model)
    paras = [(d["id"], i, p["t"]) for d in map(json.loads, open(src, encoding="utf-8")) for i, p in enumerate(d["paras"]) if p["t"]]
    with open(dst, "w", encoding="utf-8") as fh:
        for n in range(0, len(paras), 500):
            jobs = []
            for doc, i, text in paras[n:n + 500]:
                toks = words(text)
                jobs += [(doc, i, toks, a, lo, Sentence([w[0] for w in part])) for a, lo, part in windows(toks)]
            tagger.predict([j[5] for j in jobs], mini_batch_size=64)
            out: dict = {}
            for doc, i, toks, a, lo, st in jobs:
                for sp in st.get_spans(tagger.label_type):
                    k0, k1 = lo + sp.tokens[0].idx - 1, lo + sp.tokens[-1].idx - 1
                    if a <= k0 < a + STEP:
                        out.setdefault((doc, i), []).append({"t": sp.tag, "a": toks[k0][1], "b": toks[k1][2], "s": round(sp.score, 3)})
            for (doc, i), names in out.items():
                fh.write(json.dumps({"id": doc, "p": i, "names": names}, ensure_ascii=False) + "\n")
            print(min(n + 500, len(paras)), "/", len(paras), flush=True)


if __name__ == "__main__":
    main()
