import os

from dotenv import load_dotenv
from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel
from langchain_core.rate_limiters import InMemoryRateLimiter


def get_model() -> BaseChatModel:
    """Create the configured chat model with retries and rate limiting."""
    load_dotenv()

    api_key = os.getenv("GOOGLE_API_KEY", "").strip()
    model_name = os.getenv("MODEL", "").strip()

    if not api_key:
        raise ValueError("GOOGLE_API_KEY is missing. Check your .env file.")

    if not model_name:
        raise ValueError("MODEL is missing. Check your .env file.")

    requests_per_minute = int(
        os.getenv("REQUESTS_PER_MINUTE", "6")
    )

    if requests_per_minute <= 0:
        raise ValueError("REQUESTS_PER_MINUTE must be positive.")

    rate_limiter = InMemoryRateLimiter(
        requests_per_second=requests_per_minute / 60,
        check_every_n_seconds=0.1,
        max_bucket_size=1,
    )

    return init_chat_model(
        model_name,
        max_retries=3,
        rate_limiter=rate_limiter,
    )


def store_today() -> str:
    """Return the configured store date as text."""
    load_dotenv()
    return os.getenv("STORE_TODAY", "2026-12-21")


def main() -> None:
    """Make one real model call to verify the configuration."""
    model = get_model()
    reply = model.invoke("Reply with: QuickBasket model is ready.")
    print(reply.text)


if __name__ == "__main__":
    main()