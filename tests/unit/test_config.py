"""Provider database URL normalization in validated settings."""

from __future__ import annotations

from rag.core.config import Settings


def test_provider_urls_are_normalized_for_the_async_driver() -> None:
    settings = Settings(
        database_url="postgres://user:pass@db:5432/enterprise_rag?sslmode=require",
        migration_database_url="postgresql://migrator@db:5432/enterprise_rag?sslmode=require",
    )

    assert settings.database_url is not None
    assert settings.database_url.get_secret_value() == (
        "postgresql+asyncpg://user:pass@db:5432/enterprise_rag?ssl=require"
    )
    assert settings.migration_database_url is not None
    assert settings.migration_database_url.get_secret_value() == (
        "postgresql+asyncpg://migrator@db:5432/enterprise_rag?ssl=require"
    )


def test_ready_asyncpg_urls_pass_through_unchanged() -> None:
    url = "postgresql+asyncpg://rag_runtime@db:5432/enterprise_rag"
    settings = Settings(database_url=url, migration_database_url=url)

    assert settings.database_url is not None
    assert settings.database_url.get_secret_value() == url
    assert settings.migration_database_url is not None
    assert settings.migration_database_url.get_secret_value() == url


def test_empty_provider_urls_remain_unset() -> None:
    settings = Settings(database_url="", migration_database_url="")

    assert settings.database_url is None
    assert settings.migration_database_url is None
