"""Deterministic lexical stand-in for the two OpenAI calls used by Clarus.

Demonstration only. It matches words and a small synonym table, then quotes the
retrieved text. It never opens a connection and says nothing about LLM quality.
"""

import math
import re
import unicodedata
from hashlib import sha256
from html import unescape
from types import SimpleNamespace

API_KEY = "clarus-demo-synthetic-only"
LABEL = "[Resposta sintética da demonstração, sem IA real]"
STEM = 6
TOPIC_WEIGHT = 3.0
GENERIC_WEIGHT = 0.35

STOPWORDS = frozenset(
    """a ao aos as ate com como da das de dela dele do dos e ela ele em entre era essa
    esse esta estao estar este eu faco fazer fica foi ha isso ja lhe mais mas me meu
    meus minha minhas muito na nao nas nem no nos nossa nosso num numa o onde os ou
    para pela pelas pelo pelos por porque posso preciso qual quais quando quanta
    quantas quanto quantos que quem se sem ser seu seus sim sobre sua suas tambem tem
    tenho ter um uma voce""".split()
)
# Words found in almost every institutional text. They cannot select a document.
GENERIC = frozenset(
    """ano anos comeca comecam custa dever dia dias direito exige ficticia hora horas
    instituicao mes meses minima pode podem prazo primeiro real reais segunda sexta
    quinta sexta-feira termina terminam universidade empresa aurora horizonte valor
    sao cada depois data feito ultimo util uteis partir""".split()
)
# Each prefix on the right selects the topic on the left.
TOPICS = {
    "ingresso": "matricul",
    "rematricula": "rematric",
    "aulas": "aula letiv semestr",
    "provas": "provas notas",
    "frequencia": "frequenc falta aprov reprov",
    "trancamento": "tranca",
    "atendimento": "atend",
    "refeicao": "refeic alimentac",
    "saude": "saude dependent",
    "creche": "creche",
    "ferias": "ferias",
    "remoto": "remot",
    "reembolso": "reembols viage",
    "biblioteca": "bibliotec livro emprest devoluc",
    "estacionamento": "estaciona vaga moto biciclet",
}
PREFIXES = {
    prefix: topic for topic, words in TOPICS.items() for prefix in words.split()
}


def words(text):
    plain = unicodedata.normalize("NFD", text.casefold())
    plain = "".join(char for char in plain if not unicodedata.combining(char))
    return re.findall(r"[a-z0-9]+", plain)


def terms(text):
    """Map text to weighted terms. A repeated word counts once."""
    result = {}
    for word in words(text):
        if word in STOPWORDS or len(word) < 2:
            continue
        topic = next((t for p, t in PREFIXES.items() if word.startswith(p)), None)
        if topic:
            result["topic:" + topic] = TOPIC_WEIGHT
        elif word in GENERIC or word.isdigit():
            result["word:" + word] = GENERIC_WEIGHT
        else:
            result["word:" + word[:STEM]] = 1.0
    return result


def embed(text, dimensions):
    vector = [0.0] * dimensions
    for term, weight in (terms(text) or {"empty": 1.0}).items():
        digest = sha256(term.encode()).digest()
        vector[int.from_bytes(digest[:4], "big") % dimensions] += weight
    norm = math.sqrt(sum(value * value for value in vector))
    return [value / norm for value in vector]


def answer(prompt):
    """Quote the line that shares the most weight, then the most words."""
    question = unescape(prompt.rsplit("<pergunta>", 1)[1].split("</pergunta>")[0])
    wanted = terms(question)
    literal = set(words(question)) - STOPWORDS
    best = ((0.0, 0), "", "")
    for name, text in re.findall(
        r"<nome>(.*?)</nome>\n<trecho>(.*?)</trecho>", prompt, re.DOTALL
    ):
        for line in unescape(text).splitlines():
            weight = sum(wanted[term] for term in wanted.keys() & terms(line).keys())
            # One topic covers several words, so a title can tie with the answer.
            score = (weight, len(literal & set(words(line))))
            if weight and score > best[0]:
                best = (score, unescape(name), line.strip())
    if not best[1]:
        return f"{LABEL} Encontrei documentos relacionados, sem um trecho específico."
    return f"{LABEL} Trecho de “{best[1]}”: {best[2]}"


class SyntheticOpenAI:
    """Replaces openai.OpenAI, so no code path can build a real client."""

    def __init__(self, *, api_key, **kwargs):
        if api_key != API_KEY:
            raise ValueError("The demonstration only accepts its synthetic marker.")
        self.embeddings = SimpleNamespace(create=self._embed)
        self.responses = SimpleNamespace(create=self._respond)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass

    @staticmethod
    def _embed(*, input, dimensions, **kwargs):
        return SimpleNamespace(
            data=[
                SimpleNamespace(index=index, embedding=embed(text, dimensions))
                for index, text in enumerate(input)
            ]
        )

    @staticmethod
    def _respond(*, model, input, **kwargs):
        return SimpleNamespace(
            status="completed", output_text=answer(input), model=model
        )
