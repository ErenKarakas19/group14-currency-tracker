"""API'nin Data ve Messaging katmanlarına eriştiği tek nokta.

- app.data.repository (Nedim) ve app.messaging.publisher (Yağız) hazırsa onları kullanır.
- Henüz yoksa aynı sözleşmeye uyan mock'larla çalışır; modül eklenince otomatik geçer.
- Testlerde set_repository / set_publisher ile değiştirilebilir.
"""
import importlib
import logging

logger = logging.getLogger(__name__)

_repository = None
_publisher = None


def _try_import(module_name):
    try:
        return importlib.import_module(module_name)
    except ModuleNotFoundError as e:
        if e.name == module_name:  # sadece modülün kendisi yoksa mock'a düş
            return None
        raise


def get_repository():
    global _repository
    if _repository is None:
        module = _try_import("app.data.repository")
        if module is None:
            from .mocks import MockRepository

            logger.warning("app.data.repository not found; using in-memory MockRepository")
            _repository = MockRepository()
        else:
            _repository = module
    return _repository


def get_publisher():
    """Kur güncellemesini yayınlayan fonksiyonu döndürür: publish(rate: dict) -> None."""
    global _publisher
    if _publisher is None:
        module = _try_import("app.messaging.publisher")
        if module is None:
            logger.warning("app.messaging.publisher not found; updates will only be logged")
            _publisher = lambda rate: logger.info("[mock publish] rates.updated %s", rate)
        else:
            _publisher = module.publish_rate_update
    return _publisher


def set_repository(repo):
    global _repository
    _repository = repo


def set_publisher(fn):
    global _publisher
    _publisher = fn
