"""The window's interface language: Qt translators over ``locales/<code>.json``.

Widgets call ``self.tr("English")``. Qt asks each installed translator for that English,
newest first, and keeps the English when none answers. Ours answers from
the ``desktop.*`` keys; Qt's own bundled catalogue covers its standard dialog buttons.

The language is read once at start-up, before any widget is built, so a change in
Settings shows after a restart. Only the window imports this: the engine sidecar stays
Qt-free.
"""

from __future__ import annotations

from PySide6.QtCore import QCoreApplication, QLibraryInfo, QLocale, QTranslator

from shared.i18n import SOURCE_LANGUAGE, catalog, desktop_key, resolve


class JsonTranslator(QTranslator):
    """Answers ``tr()`` from an English -> translation map."""

    def __init__(self, strings: dict[str, str], parent=None) -> None:
        super().__init__(parent)
        self._strings = dict(strings)

    def translate(self, context, source_text, disambiguation=None, n=-1) -> str | None:  # noqa: ARG002
        # None reaches Qt as a null QString, which tells it to ask the next translator and
        # then keep the English. "" would be an empty, non-null answer: a blank label.
        return self._strings.get(source_text or "")

    def isEmpty(self) -> bool:  # noqa: N802 (Qt's name)
        return not self._strings


def install(app: QCoreApplication, preference: str | None) -> str:
    """Install the translators for the saved choice (or the system language); return its code."""
    code = resolve(preference, QLocale.system().name())
    if code == SOURCE_LANGUAGE:
        return code
    installed = []
    qt = QTranslator(app)
    if qt.load(QLocale(code), "qtbase", "_", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        if app.installTranslator(qt):
            installed.append(qt)
    ours = JsonTranslator(catalog(code, keys=desktop_key), app)
    if not ours.isEmpty() and app.installTranslator(ours):
        installed.append(ours)
    # Keep the Python objects alive for as long as the application is.
    app.setProperty("decalove_language", code)
    app._decalove_translators = installed  # type: ignore[attr-defined]
    return code
