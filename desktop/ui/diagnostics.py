"""Providers, usage, privacy verification, database health and logs."""

from __future__ import annotations

import html
import json

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QTextBrowser, QVBoxLayout, QWidget

from desktop.bridge import EngineBridge


class DiagnosticsPage(QWidget):
    def __init__(self, bridge: EngineBridge, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.bridge = bridge
        self.data_dir = ""
        self.report = QTextBrowser()
        self.report.setAccessibleName(self.tr("Diagnostics report"))
        self.logs = QPlainTextEdit(readOnly=True)
        self.logs.setAccessibleName(self.tr("Engine log"))
        row = QHBoxLayout()
        for label, slot in ((self.tr("Refresh"), self.refresh), (self.tr("Verify local-only"), self.verify),
                            (self.tr("Check database"), self.integrity), (self.tr("Show log"), self.show_logs),
                            (self.tr("Open data folder"), self.open_data)):
            button = QPushButton(label, clicked=slot)
            button.setAccessibleName(label)
            row.addWidget(button)
        row.addStretch(1)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(self.tr("Providers and diagnostics"), objectName="title"))
        layout.addLayout(row)
        layout.addWidget(self.report, 2)
        layout.addWidget(self.logs, 1)

    def _section(self, title: str, body: str) -> None:
        self.report.append(f"<h3>{html.escape(title)}</h3>{body}")

    def refresh(self) -> None:
        self.report.clear()

        def health(result, error) -> None:
            if error:
                self._section(self.tr("Engine"), html.escape(str(error)))
                return
            self.data_dir = result["data_dir"]
            self._section(self.tr("Engine"), "<br>".join(
                f"{html.escape(k)}: {html.escape(str(v))}" for k, v in result.items()))

        def providers(result, error) -> None:
            if error:
                return
            rows = []
            for domain in ("llm", "tts", "image"):
                info = result[domain]
                endpoint = info.get("endpoint") or info.get("primary") or {}
                rows.append(f"<b>{domain}</b>: {'on' if info['enabled'] else 'off'} · "
                            f"{html.escape(endpoint.get('base_url', ''))} {html.escape(endpoint.get('model', ''))} · "
                            f"{endpoint.get('location', '')}" + ("" if endpoint.get("allowed", True) else " · blocked by privacy mode"))
            if result["llm"].get("last_error"):
                error_ = result["llm"]["last_error"]
                rows.append(f"last LLM error ({html.escape(error_['kind'])}): {html.escape(error_['message'])}")
            for blocked in result.get("blocked", []):
                rows.append(f"refused: {html.escape(blocked['domain'])} → {html.escape(blocked['host'])}: "
                            f"{html.escape(blocked['reason'])}")
            reach = ", ".join(result.get("cloud_endpoints") or []) or self.tr("nothing")
            rows.insert(0, self.tr("<b>Can reach the cloud:</b> {reach}").format(reach=html.escape(reach)))
            self._section(self.tr("Providers (privacy: {mode})").format(mode=result["privacy"]), "<br>".join(rows))

        def usage(result, error) -> None:
            if error:
                return
            rows = [f"{html.escape(r['domain'])} {html.escape(r['endpoint'])} ({r['location']}): "
                    f"{r['prompt_tokens']}+{r['completion_tokens']} tokens" for r in result["rows"]]
            cost = result.get("estimated_usd")
            rows.append(self.tr("Cloud tokens this month: {n}").format(n=result["cloud_tokens"]) +
                        (self.tr(" · estimated ${cost:.2f} (an estimate)").format(cost=cost) if cost is not None else ""))
            if result.get("warning"):
                rows.append(self.tr("<b>Warning:</b> the monthly cloud budget is nearly used up."))
            rows.append(self.tr("Local models are not free: they use your electricity, storage and hardware."))
            self._section(self.tr("Usage this month"), "<br>".join(rows))

        self.bridge.request("engine.health", {}, health)
        self.bridge.request("providers.status", {}, providers)
        self.bridge.request("usage.get", {}, usage)

    def verify(self) -> None:
        def done(result, error) -> None:
            if error:
                self._section(self.tr("Local-only check"), html.escape(str(error)))
                return
            rows = [f"<b>{html.escape(result['verdict'])}</b>", html.escape(result["self_test"]),
                    self.tr("Telemetry: {t}").format(t=result["telemetry"])]
            rows += [f"{r['domain']}: {html.escape(r['url'] or '-')} ({r['location']}, "
                     f"{'enabled' if r['enabled'] else 'disabled'})" for r in result["endpoints"]]
            self._section(self.tr("Local-only check"), "<br>".join(rows))
        self.bridge.request("diagnostics.verify_local_only", {}, done)

    def integrity(self) -> None:
        self.bridge.request("diagnostics.integrity", {}, lambda r, e: self._section(
            self.tr("Database"), html.escape(str(e) if e else json.dumps(r))))

    def show_logs(self) -> None:
        self.bridge.request("logs.tail", {"lines": 400}, lambda r, e: self.logs.setPlainText(
            str(e) if e else "\n".join(r["lines"])))

    def open_data(self) -> None:
        if self.data_dir:
            QDesktopServices.openUrl(QUrl.fromLocalFile(self.data_dir))
