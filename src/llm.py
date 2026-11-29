from functools import lru_cache

from langchain_openai import ChatOpenAI, OpenAIEmbeddings

from .settings import CHAT_MODEL, EMBEDDING_MODEL, GMS_BASE_URL, GMS_KEY


def require_key() -> None:
    if not GMS_KEY:
        raise RuntimeError("GMS_KEY가 설정되지 않았습니다. .env 파일을 확인하세요.")


@lru_cache(maxsize=1)
def chat_model() -> ChatOpenAI:
    require_key()
    return ChatOpenAI(model=CHAT_MODEL, api_key=GMS_KEY, base_url=GMS_BASE_URL, temperature=0.1)


@lru_cache(maxsize=1)
def embeddings() -> OpenAIEmbeddings:
    require_key()
    return OpenAIEmbeddings(model=EMBEDDING_MODEL, api_key=GMS_KEY, base_url=GMS_BASE_URL)
