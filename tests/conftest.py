"""При pytest требуем запрет сети через настройку pytest-socket."""
import pytest


def pytest_configure(config: pytest.Config) -> None:
    """Намеренно не запускать тесты с ослабленной изоляцией."""
    if not config.getoption("--disable-socket", default=False):
        raise pytest.UsageError("Для тестов требуется --disable-socket")
