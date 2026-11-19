"""
Тонкая обёртка над провайдером. Всё, что знает остальной код о модели.

Два смысла у этого файла. Первый — провайдер меняется в одном месте.
Второй важнее: есть FakeLLM, и благодаря ему весь слой вокруг модели
тестируется без сети, без ключа и без денег. Тесты, которые ходят
в интернет, перестают запускаться примерно через неделю.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Protocol, TypeVar

from pydantic import BaseModel, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

for _n in ("google_genai.models", "google.genai.models"):
    logging.getLogger(_n).setLevel(logging.ERROR)

T = TypeVar("T", bound=BaseModel)

# Провайдер иногда отвечает 503 «высокий спрос». Это не ошибка кода
# и не повод рушить партию: подождать и повторить. Три попытки с ростом
# паузы покрывают почти все такие всплески.
RETRY_ON = ("503", "UNAVAILABLE", "429", "RESOURCE_EXHAUSTED", "500",
            "INTERNAL", "rate_limit", "overloaded", "server_error")
RETRIES = 3


def _with_retries(call, what: str):
    delay = 1.0
    for attempt in range(RETRIES):
        try:
            return call()
        except Exception as exc:
            text = str(exc)
            last = attempt == RETRIES - 1
            if last or not any(code in text for code in RETRY_ON):
                raise
            logging.getLogger("aidm").warning(
                "%s: provider busy, retrying in %.0fs", what, delay)
            time.sleep(delay)
            delay *= 2
    raise RuntimeError("unreachable")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    gemini_api_key: str = ""
    gpt_api_key: str = ""

    # Какой облачный провайдер: openai или gemini. Модели задаются ниже
    # и должны соответствовать выбранному — идентификаторы у них разные.
    provider: str = "openai"

    # Где разбирать фразу игрока: "cloud" или "ollama" (локально).
    propose_backend: str = "cloud"
    ollama_model: str = "llama3:8b"
    ollama_host: str = "http://localhost:11434"
    # Ждать классификацию минуту — уже бессмысленно: столько она занимает
    # только когда что-то сломалось, а знать об этом надо быстро.
    ollama_timeout: int = 45
    # Режим размышления у thinking-моделей. Для propose он вреден, см. _chat.
    ollama_think: bool = False
    # Разные задачи — разные модели. propose это перевод фразы в один из
    # четырнадцати глаголов, с ним справится и самая быстрая; narrate пишет
    # прозу, и вот тут экономить нельзя.
    dm_model_propose: str = "gpt-6-luna"
    dm_model_narrate: str = "gpt-6.1-terra"

    # Уровень размышления. Для нас "none" — и это не экономия на спичках:
    # токены размышления биллятся как выход, по самой дорогой ставке,
    # а выход у нас и так две трети счёта. Классификации фразы в глагол
    # рассуждать не о чем, а проза пишется по персоне и примерам, а не
    # выводится логически.
    openai_effort: str = "none"


@dataclass(frozen=True)
class Call:
    """Один вызов модели: сколько занял и во что обошёлся.

    Токены приходят от провайдера, а не считаются нами. Своя оценка
    «символы делить на четыре» годится прикинуть порядок, но платишь
    ты по счётчику провайдера, и расходятся они заметно.
    """

    what: str
    seconds: float
    prompt_chars: int
    prompt_tokens: int = 0
    cached_tokens: int = 0
    output_tokens: int = 0
    reasoning_tokens: int = 0

    @property
    def cached_share(self) -> float:
        return self.cached_tokens / self.prompt_tokens if self.prompt_tokens else 0.0


def _usage(resp) -> tuple[int, int, int, int]:
    """Вытащить (вход, из кэша, выход, размышление) из ответа провайдера.

    Защитно и по двум формам сразу. Gemini кладёт всё плоско в
    usage_metadata, OpenAI — в usage, причём кэш и размышление прячет
    на уровень глубже, в input_tokens_details и output_tokens_details.
    Падать из-за счётчика посреди партии недопустимо, поэтому не нашли —
    вернули нули, и Timing просто не покажет токены.
    """
    usage = getattr(resp, "usage_metadata", None) or getattr(resp, "usage", None)
    if usage is None:
        return 0, 0, 0, 0

    def pick(obj, *names: str) -> int:
        for n in names:
            v = getattr(obj, n, None)
            if isinstance(v, int):
                return v
        return 0

    inp = getattr(usage, "input_tokens_details", None)
    out = getattr(usage, "output_tokens_details", None)

    return (pick(usage, "prompt_token_count", "input_tokens"),
            pick(usage, "cached_content_token_count", "total_cached_tokens")
            or pick(inp, "cached_tokens"),
            pick(usage, "candidates_token_count", "output_tokens"),
            pick(usage, "thoughts_token_count") or pick(out, "reasoning_tokens"))


@dataclass
class Timing:
    """Сколько заняли вызовы на этом ходу. Без этого оптимизировать нечего:
    сеть, обработка промпта и генерация — три разные беды с разной починкой."""

    calls: list[Call] = field(default_factory=list)

    def add(self, what: str, seconds: float, prompt_chars: int,
            resp=None) -> None:
        counts = _usage(resp) if resp is not None else (0, 0, 0, 0)
        self.calls.append(Call(what, seconds, prompt_chars, *counts))

    @property
    def total(self) -> float:
        return sum(c.seconds for c in self.calls)

    @property
    def prompt_tokens(self) -> int:
        return sum(c.prompt_tokens for c in self.calls)

    @property
    def cached_tokens(self) -> int:
        return sum(c.cached_tokens for c in self.calls)

    def __str__(self) -> str:
        parts = []
        for c in self.calls:
            bit = f"{c.what} {c.seconds:.1f}s/{c.prompt_chars // 1000}k"
            if c.prompt_tokens:
                bit += f" {c.prompt_tokens}tok"
                # Ноль кэша показываем явно: молчание здесь читалось бы
                # как «кэш работает», а он может просто не дотягивать
                # до минимального порога модели.
                bit += (f" ({c.cached_share:.0%} cached)" if c.cached_tokens
                        else " (cache miss)")
            if c.reasoning_tokens:
                # Размышление биллится как выход, то есть по самой дорогой
                # ставке. Видеть его надо всегда: молча оно не заметно,
                # а в счёте заметно очень.
                bit += f" +{c.reasoning_tokens}think"
            parts.append(bit)
        return " + ".join(parts) + f" = {self.total:.1f}s"


class LLM(Protocol):
    timing: Timing

    def structured(self, prompt: str, schema: type[T]) -> T | None: ...
    def text(self, prompt: str) -> str: ...
    def stream(self, prompt: str) -> Iterator[str]: ...


class GeminiLLM:
    def __init__(self, settings: Settings | None = None):
        from google import genai

        self.s = settings or Settings()
        if not self.s.gemini_api_key:
            raise RuntimeError("no GEMINI_API_KEY in .env")
        self.client = genai.Client(api_key=self.s.gemini_api_key)
        self.timing = Timing()

    def structured(self, prompt: str, schema: type[T]) -> T | None:
        """Возвращает None, если модель выдала невалидное.

        None здесь — не исключение, а ожидаемый исход: вызывающий код
        решит, повторить или откатиться на безопасное действие.
        """
        started = time.monotonic()
        resp = _with_retries(lambda: self.client.models.generate_content(
            model=self.s.dm_model_propose,
            contents=prompt,
            config={"response_mime_type": "application/json",
                    "response_schema": schema},
        ), "propose")
        self.timing.add("propose", time.monotonic() - started, len(prompt), resp)
        parsed = getattr(resp, "parsed", None)
        if isinstance(parsed, schema):
            return parsed
        try:
            return schema.model_validate_json(resp.text or "")
        except (ValidationError, json.JSONDecodeError, TypeError):
            return None

    def text(self, prompt: str) -> str:
        started = time.monotonic()
        resp = _with_retries(lambda: self.client.models.generate_content(
            model=self.s.dm_model_narrate, contents=prompt), "narrate")
        self.timing.add("narrate", time.monotonic() - started, len(prompt), resp)
        return (resp.text or "").strip()

    def stream(self, prompt: str) -> Iterator[str]:
        """Проза кусками, по мере генерации.

        Общее время то же, но игрок начинает читать через полсекунды
        вместо четырёх. Для текстовой игры это самая дешёвая оптимизация
        из всех: воспринимаемая задержка падает в разы, не меняя ничего
        по сути.
        """
        started = time.monotonic()
        first = True
        stream = _with_retries(
            lambda: self.client.models.generate_content_stream(
                model=self.s.dm_model_narrate, contents=prompt), "narrate")
        last_chunk = None
        for chunk in stream:
            if first:
                self.timing.add("narrate(first chunk)",
                                time.monotonic() - started, len(prompt))
                first = False
            last_chunk = chunk
            if chunk.text:
                yield chunk.text
        # Счётчики провайдер присылает в последнем куске, а не в первом,
        # поэтому отдельной записью в конце — иначе токенов не видно вовсе.
        if last_chunk is not None:
            self.timing.add("narrate(total)", time.monotonic() - started,
                            len(prompt), last_chunk)


class OpenAILLM:
    """OpenAI Responses API. Две модели: дешёвая на разбор, дорогая на прозу.

    Кэш здесь наконец работает. У Gemini implicit caching включался от
    4096 токенов, а весь наш промпт — 2565, поэтому не включался никогда.
    У OpenAI порог 1024, префикс из персоны и примеров его проходит,
    и для Terra кэшированный вход идёт по 0.05 от обычной ставки.
    Ровно поэтому персона стоит в начале промпта и её нельзя двигать.
    """

    def __init__(self, settings: Settings | None = None):
        from openai import OpenAI

        self.s = settings or Settings()
        if not self.s.gpt_api_key:
            raise RuntimeError("no GPT_API_KEY in .env")
        self.client = OpenAI(api_key=self.s.gpt_api_key)
        self.timing = Timing()

    def _opts(self, cache_key: str) -> dict:
        return {
            "reasoning": {"effort": self.s.openai_effort},
            # Запросы с одним ключом провайдер направляет в один кэш,
            # что заметно повышает долю попаданий.
            "prompt_cache_key": cache_key,
        }

    def structured(self, prompt: str, schema: type[T]) -> T | None:
        """None — ожидаемый исход, а не катастрофа: вызывающий решит,
        повторить или откатиться на безопасное действие."""
        started = time.monotonic()
        resp = _with_retries(lambda: self.client.responses.parse(
            model=self.s.dm_model_propose,
            input=[{"role": "user", "content": prompt}],
            text_format=schema,
            **self._opts("aidm-propose"),
        ), "propose")
        self.timing.add("propose", time.monotonic() - started, len(prompt), resp)
        parsed = getattr(resp, "output_parsed", None)
        if isinstance(parsed, schema):
            return parsed
        try:
            return schema.model_validate_json(resp.output_text or "")
        except (ValidationError, json.JSONDecodeError, TypeError, AttributeError):
            return None

    def text(self, prompt: str) -> str:
        started = time.monotonic()
        resp = _with_retries(lambda: self.client.responses.create(
            model=self.s.dm_model_narrate,
            input=[{"role": "user", "content": prompt}],
            **self._opts("aidm-narrate"),
        ), "narrate")
        self.timing.add("narrate", time.monotonic() - started, len(prompt), resp)
        return (resp.output_text or "").strip()

    def stream(self, prompt: str) -> Iterator[str]:
        """Проза кусками. Общее время то же, но игрок начинает читать
        через полсекунды вместо четырёх."""
        started = time.monotonic()
        first = True
        stream = _with_retries(lambda: self.client.responses.create(
            model=self.s.dm_model_narrate,
            input=[{"role": "user", "content": prompt}],
            stream=True,
            **self._opts("aidm-narrate"),
        ), "narrate")
        final = None
        for event in stream:
            kind = getattr(event, "type", "")
            if kind == "response.output_text.delta":
                if first:
                    self.timing.add("narrate(first chunk)",
                                    time.monotonic() - started, len(prompt))
                    first = False
                if event.delta:
                    yield event.delta
            elif kind == "response.completed":
                final = getattr(event, "response", None)
        # Счётчики приезжают только в завершающем событии.
        if final is not None:
            self.timing.add("narrate(total)", time.monotonic() - started,
                            len(prompt), final)


class OllamaLLM:
    """Локальная модель для propose.

    Зачем она здесь: ход стоит двух запросов, а лимит бесплатного тарифа
    считается в запросах в сутки. Убрав один из двух, получаешь вдвое
    больше ходов, не заплатив ничего — и попутно теряешь сетевую задержку
    в том вызове, где она была лишней.

    Задача пропоузу под стать: классификация фразы в один из четырнадцати
    глаголов на промпте в полкилобайта. Прозу локальной моделью писать
    не надо — narrate остаётся на облачной.
    """

    def __init__(self, settings: Settings | None = None):
        import httpx

        self.s = settings or Settings()
        self.model = self.s.ollama_model
        self.client = httpx.Client(base_url=self.s.ollama_host,
                                   timeout=self.s.ollama_timeout)
        self.timing = Timing()
        self._httpx = httpx

    def _chat(self, prompt: str, fmt: dict | None = None) -> str:
        """Один запрос к локальной модели.

        think=False здесь не из экономии. Thinking-модель хочет сначала
        выдать блок рассуждений, а format держит её грамматикой JSON-схемы
        и этого не позволяет. Эти два требования упираются друг в друга,
        и генерация уходит в стену до самого таймаута — ровно так qwen3.5
        молчал две минуты на фразе «I go to the corridor».

        num_predict — вторая страховка от того же: ответ по схеме короткий,
        и если модель пишет пятисотый токен, она уже не классифицирует.
        """
        body: dict = {"model": self.model, "stream": False,
                      "messages": [{"role": "user", "content": prompt}],
                      "options": {"num_predict": 512}}
        if fmt is not None:
            body["format"] = fmt
        if not self.s.ollama_think:
            body["think"] = False

        try:
            resp = self._post(body)
        except self._httpx.TimeoutException as exc:
            raise RuntimeError(
                f"Ollama не ответила за {self.s.ollama_timeout}s "
                f"({self.model}). Обычно это не зависший сервер, а модель, "
                f"которая не может уложиться в схему: проверь, что think "
                f"выключен, и попробуй модель поменьше.") from exc
        except self._httpx.ConnectError as exc:
            raise RuntimeError(
                f"Ollama не слушает {self.s.ollama_host}. "
                f"Запущена ли она? ({exc})") from exc
        except Exception as exc:
            raise RuntimeError(
                f"Ollama ответила ошибкой на модели {self.model}. "
                f"Есть ли она в ollama list? ({exc})") from exc

        return resp.json()["message"]["content"]

    def _post(self, body: dict):
        """Послать запрос, пережив модель без поддержки think.

        Документация не говорит, что делает сервер с think на обычной
        модели, поэтому не гадаем: получили отказ — повторяем без него.
        """
        try:
            resp = self.client.post("/api/chat", json=body)
            resp.raise_for_status()
            return resp
        except self._httpx.HTTPStatusError:
            if "think" not in body:
                raise
            body = {k: v for k, v in body.items() if k != "think"}
            resp = self.client.post("/api/chat", json=body)
            resp.raise_for_status()
            return resp

    def structured(self, prompt: str, schema: type[T]) -> T | None:
        started = time.monotonic()
        # Ollama принимает JSON Schema в поле format — тот самый документ,
        # который Pydantic умеет отдавать сам.
        raw = self._chat(prompt, fmt=schema.model_json_schema())
        self.timing.add("propose(local)", time.monotonic() - started, len(prompt))
        try:
            return schema.model_validate_json(raw)
        except (ValidationError, json.JSONDecodeError, TypeError):
            return None

    def text(self, prompt: str) -> str:
        started = time.monotonic()
        out = self._chat(prompt)
        self.timing.add("narrate(local)", time.monotonic() - started, len(prompt))
        return out.strip()

    def stream(self, prompt: str) -> Iterator[str]:
        yield self.text(prompt)


class SplitLLM:
    """Два разных бэкенда на два разных вызова.

    Это не оптимизация ради копеек, а следствие того, что у propose
    и narrate разные требования к классу модели: перевод фразы в глагол
    решает самая дешёвая, прозу — нет.
    """

    def __init__(self, propose_with, narrate_with):
        self.propose_with = propose_with
        self.narrate_with = narrate_with
        self.timing = Timing()

    def structured(self, prompt: str, schema: type[T]) -> T | None:
        out = self.propose_with.structured(prompt, schema)
        self._collect(self.propose_with)
        return out

    def text(self, prompt: str) -> str:
        out = self.narrate_with.text(prompt)
        self._collect(self.narrate_with)
        return out

    def stream(self, prompt: str) -> Iterator[str]:
        yield from self.narrate_with.stream(prompt)
        self._collect(self.narrate_with)

    def _collect(self, backend) -> None:
        inner = getattr(backend, "timing", None)
        if inner and inner.calls:
            self.timing.calls.extend(inner.calls)
            inner.calls.clear()


def cloud_llm(settings: Settings | None = None):
    """Облачный провайдер по настройке. Идентификаторы моделей у них
    разные, так что менять provider без смены DM_MODEL_* бессмысленно."""
    s = settings or Settings()
    if s.provider.lower() == "gemini":
        return GeminiLLM(s)
    if s.provider.lower() == "openai":
        return OpenAILLM(s)
    raise RuntimeError(f"unknown PROVIDER {s.provider!r}: openai or gemini")


def make_llm(settings: Settings | None = None):
    """Собрать модель по настройкам. Единственное место, где это решается."""
    s = settings or Settings()
    cloud = cloud_llm(s)
    if s.propose_backend.lower() == "ollama":
        return SplitLLM(propose_with=OllamaLLM(s), narrate_with=cloud)
    return cloud


class FakeLLM:
    """Модель для тестов. Отдаёт заготовленное по очереди и помнит промпты.

    Благодаря ей можно проверить главное: что при невалидном ответе
    пайплайн не падает, а откатывается на freeform; и что в промпт
    не попало то, чего персонаж знать не должен.
    """

    def __init__(self, structured: list[BaseModel | None] | None = None,
                 texts: list[str] | None = None):
        self.structured_queue = list(structured or [])
        self.text_queue = list(texts or [])
        self.prompts: list[str] = []
        self.timing = Timing()

    def structured(self, prompt: str, schema: type[T]) -> T | None:
        self.prompts.append(prompt)
        return self.structured_queue.pop(0) if self.structured_queue else None

    def text(self, prompt: str) -> str:
        self.prompts.append(prompt)
        return self.text_queue.pop(0) if self.text_queue else "(empty)"

    def stream(self, prompt: str) -> Iterator[str]:
        yield self.text(prompt)
